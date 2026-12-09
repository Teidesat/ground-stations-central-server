# apps/control/management/commands/simulate_satellite.py
"""Simulador del satélite TEIDESAT para demostraciones (JTI).

Escribe en la base de datos, cada pocos segundos, lo que enviaría el satélite
a través de las estaciones de tierra (telemetría, eventos y estados) y reacciona
a los comandos que envían los visitantes desde Fomalhaut.

Uso (dentro del contenedor de la aplicación):
    python manage.py simulate_satellite              # intervalo de 5 s
    python manage.py simulate_satellite --interval 3
    python manage.py simulate_satellite --clean      # borra antes los mensajes de control

SOLO PARA DEMOSTRACIONES. No usar contra una base de datos con datos reales.
"""

import math
import random
import time

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.control.models import (CommandMessage, EventMessage,
                                 StatusMessage, TelemetryMessage)

# Piezas con sensor de temperatura: módulo de telemetría -> componente del
# diagrama de Sensores de Fomalhaut que se marca como averiado si se sobrecalienta.
THERMAL_MODULES = {
    "eps_storage": {"base": 22.0, "component": "bms"},
    "obc_transceptor": {"base": 30.0, "component": "obc"},
    "lomoboard": {"base": 26.0, "component": "eps_general"},
    "pyl_controller": {"base": 23.0, "component": "eps_payload"},
}

# Nombre del calentador (parámetro "heater" del comando) -> módulo que calienta.
HEATERS = {
    "battery": "eps_storage",
    "eps": "eps_storage",
    "obc": "obc_transceptor",
    "lomoboard": "lomoboard",
    "payload": "pyl_controller",
}

OVERTEMP_LIMIT = 40.0       # °C a partir de los que salta la alarma
MAX_TEMP = 65.0             # tope aunque nadie apague el calentador
HEATING_PER_SECOND = 0.6    # °C/s con el calentador encendido
COOLING_FACTOR = 0.08       # fracción de la diferencia que se recupera por segundo
OPTICAL_CYCLE_S = 360       # cada cuánto pasa el satélite sobre la estación óptica
OPTICAL_PASS_S = 120        # cuánto dura el pase óptico

# Estado "sano" de todos los componentes del diagrama de Sensores.
HEALTHY_COMPONENTS = {
    **{f"solar_panel_{i}": "working" for i in range(1, 10)},
    **{f"mppt_{i}": "working" for i in range(1, 10)},
    "bms": "working", "eps_general": "working", "eps_ttc": "working",
    "eps_payload": "working", "led_drivers": "working", "leds": "working",
    "microcontroller": "working", "imu": "working", "obc": "working",
    "memories": "working", "temporizador": "working",
}


class Command(BaseCommand):
    help = "Simula el satélite TEIDESAT para demostraciones (telemetría, eventos, estados y comandos)."

    def add_arguments(self, parser):
        parser.add_argument("--interval", type=float, default=5.0,
                            help="Segundos entre envíos de telemetría (por defecto 5).")
        parser.add_argument("--pass-events", action="store_true",
                            help="Registra eventos LINK_ACQUIRED/LINK_LOST en cada pase óptico "
                                 "(desactivado por defecto para no llenar el historial).")
        parser.add_argument("--clean", action="store_true",
                            help="Borra antes todos los mensajes de control (telemetría, eventos, estados y comandos).")

    # ------------------------------------------------------------------ ciclo
    def handle(self, *args, **options):
        interval = max(1.0, options["interval"])
        self.pass_events = options["pass_events"]

        if options["clean"]:
            for model in (TelemetryMessage, EventMessage, StatusMessage, CommandMessage):
                model.objects.all().delete()
            self.stdout.write(self.style.WARNING("Mensajes de control anteriores borrados."))

        self.temps = {m: cfg["base"] for m, cfg in THERMAL_MODULES.items()}
        self.heating = set()          # módulos con el calentador encendido
        self.overheated = set()       # módulos por encima del límite (para no repetir la alarma)
        self.mode = "NOMINAL"
        self.battery = 7.6
        self.optical_pass = False
        self.start = time.monotonic()
        self.last_status = 0.0
        # Solo se atienden los comandos que lleguen a partir de ahora.
        last = CommandMessage.objects.order_by("-id").first()
        self.last_command_id = last.id if last else 0

        self._event("OBC", "INFO", "SIMULATION_START", "Satellite simulator online")
        self._status()
        self.stdout.write(self.style.SUCCESS(
            f"Simulador en marcha (cada {interval:g} s). Ctrl+C para detenerlo."))

        try:
            while True:
                elapsed = time.monotonic() - self.start
                self._process_commands()
                self._update_temperatures(interval, elapsed)
                self._telemetry(elapsed)
                self._optical_pass(elapsed)
                if elapsed - self.last_status >= 15:
                    self._status()
                    self.last_status = elapsed
                self._print_line()
                time.sleep(interval)
        except KeyboardInterrupt:
            self._event("OBC", "INFO", "SIMULATION_STOP", "Satellite simulator stopped")
            self.stdout.write("\nSimulador detenido.")

    # ------------------------------------------------------------- comandos
    def _process_commands(self):
        new = CommandMessage.objects.filter(id__gt=self.last_command_id).order_by("id")
        for cmd in new:
            self.last_command_id = cmd.id
            if cmd.status != "SENT":
                continue  # p. ej. FAILED: no llegó a la estación
            params = cmd.parameters or {}
            ctype = cmd.command_type

            if ctype == "THERMAL_CONTROL":
                module = HEATERS.get(str(params.get("heater", "battery")).lower(), "eps_storage")
                if params.get("on", True):
                    self.heating.add(module)
                    self._event("THERMAL", "WARNING", "HEATER_ON",
                                f"Heater for {module} switched ON")
                else:
                    self.heating.discard(module)
                    self._event("THERMAL", "INFO", "HEATER_OFF",
                                f"Heater for {module} switched OFF")

            elif ctype == "CHANGE_MODE":
                new_mode = str(params.get("mode", "NOMINAL")).upper()
                self.mode = new_mode
                if new_mode == "SAFE":
                    self.heating.clear()  # en modo seguro se apagan los calentadores
                self._event("OBC", "INFO", "MODE_CHANGED", f"Satellite mode changed to {new_mode}")
                self._status()

            elif ctype == "TAKE_PICTURE":
                exposure = params.get("exposure_ms", 10)
                self._event("PAYLOAD", "INFO", "IMAGE_CAPTURED",
                            f"Image captured (exposure {exposure} ms)")

            elif ctype == "PAYLOAD_POWER":
                state = "ON" if params.get("on", True) else "OFF"
                self._event("PAYLOAD", "INFO", "PAYLOAD_POWER", f"Payload power {state}")

            else:
                self._event(cmd.subsystem or "OBC", "INFO", "COMMAND_EXECUTED",
                            f"{ctype} executed")

            cmd.status = "EXECUTED"
            cmd.execution_time = timezone.now()
            cmd.save(update_fields=["status", "execution_time"])
            self.stdout.write(self.style.SUCCESS(f"  ← comando {ctype} ejecutado"))

    # ---------------------------------------------------------- temperaturas
    def _update_temperatures(self, dt, elapsed):
        for module, cfg in THERMAL_MODULES.items():
            # Oscilación suave (órbita día/noche) + pequeño ruido.
            target = cfg["base"] + 3 * math.sin(elapsed / 60 + hash(module) % 7) + random.uniform(-0.3, 0.3)
            if self.mode == "SAFE":
                target -= 4
            if module in self.heating:
                self.temps[module] = min(MAX_TEMP, self.temps[module] + HEATING_PER_SECOND * dt)
            else:
                self.temps[module] += (target - self.temps[module]) * min(1.0, COOLING_FACTOR * dt)

            temp = self.temps[module]
            if temp > OVERTEMP_LIMIT and module not in self.overheated:
                self.overheated.add(module)
                self._event("THERMAL", "CRITICAL", "OVERTEMP",
                            f"{module} temperature above {OVERTEMP_LIMIT:g} C ({temp:.1f} C)")
                self._status()
            elif temp < OVERTEMP_LIMIT - 3 and module in self.overheated:
                self.overheated.discard(module)
                self._event("THERMAL", "INFO", "TEMP_NOMINAL",
                            f"{module} temperature back to nominal ({temp:.1f} C)")
                self._status()

    # -------------------------------------------------------------- mensajes
    def _telemetry(self, elapsed):
        now = timezone.now()
        for module, temp in self.temps.items():
            TelemetryMessage.objects.create(
                source="satellite", destination="fomalhaut", timestamp=now,
                subsystem="THERMAL", module=module, value=round(temp, 1), unit="C")
        # La batería se descarga un poco con los calentadores encendidos.
        drain = 0.01 * len(self.heating)
        self.battery = max(6.2, min(8.2, self.battery - drain + random.uniform(-0.01, 0.012)))
        TelemetryMessage.objects.create(
            source="radio_station", destination="fomalhaut", timestamp=now,
            subsystem="EPS", module="battery_voltage", value=round(self.battery, 2), unit="V")

    def _optical_pass(self, elapsed):
        in_pass = (elapsed % OPTICAL_CYCLE_S) < OPTICAL_PASS_S
        # Los pases se ven en la tarjeta de estado del enlace óptico (por la
        # telemetría). Los eventos solo se registran si se pide con --pass-events.
        if self.pass_events and in_pass and not self.optical_pass:
            self._event("COMMS", "INFO", "LINK_ACQUIRED", "Optical link acquired (satellite pass)")
        elif self.pass_events and not in_pass and self.optical_pass:
            self._event("COMMS", "WARNING", "LINK_LOST", "Optical link lost (end of pass)")
        self.optical_pass = in_pass
        if in_pass:
            TelemetryMessage.objects.create(
                source="optical_station", destination="fomalhaut", timestamp=timezone.now(),
                subsystem="COMMS", module="optical_link_snr",
                value=round(random.uniform(12, 18), 1), unit="dB")

    def _status(self):
        components = dict(HEALTHY_COMPONENTS)
        for module in self.overheated:
            components[THERMAL_MODULES[module]["component"]] = "notWorking"
        StatusMessage.objects.create(
            source="satellite", destination="fomalhaut", timestamp=timezone.now(),
            subsystem="GENERAL", mode=self.mode,
            state={**components, "battery_voltage": round(self.battery, 2)})

    def _event(self, subsystem, severity, code, description):
        EventMessage.objects.create(
            source="satellite", destination="fomalhaut", timestamp=timezone.now(),
            subsystem=subsystem, severity=severity, code=code, description=description)
        style = {"CRITICAL": self.style.ERROR, "WARNING": self.style.WARNING}.get(severity, str)
        self.stdout.write(style(f"  ! {severity} {code}: {description}"))

    def _print_line(self):
        temps = " | ".join(f"{m.split('_')[0]} {t:5.1f}C" for m, t in self.temps.items())
        heat = f" | calentando: {', '.join(sorted(self.heating))}" if self.heating else ""
        optical = "óptico ON " if self.optical_pass else "óptico off"
        self.stdout.write(f"[{self.mode}] {temps} | bat {self.battery:.2f}V | {optical}{heat}")
