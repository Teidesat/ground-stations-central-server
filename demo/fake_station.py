# demo/fake_station.py
"""Estaciones de tierra falsas para demostraciones (JTI).

Levanta dos servidores HTTP mínimos en el mismo contenedor que el GSCS:
  - Estación de radio (RGS)  -> puerto 20002 (RGS_URL)
  - Estación óptica (OGS)    -> puerto 20003 (OGS_URL)

Aceptan los comandos que reenvía el GSCS (POST /commands), así los comandos
enviados desde Fomalhaut llegan "al satélite" en lugar de fallar. El simulador
(python manage.py simulate_satellite) los marca después como EXECUTED.

Uso (dentro del contenedor de la aplicación):
    python demo/fake_station.py

SOLO PARA DEMOSTRACIONES.
"""

import threading
from datetime import datetime, timezone

import uvicorn
from fastapi import FastAPI, Request


def create_station(name: str) -> FastAPI:
    app = FastAPI(title=f"Fake {name}")

    @app.post("/commands")
    async def receive_command(request: Request):
        body = await request.json()
        print(f"[{name}] comando recibido: {body.get('command_type')} -> {body.get('destination')}",
              flush=True)
        return {
            "ack": True,
            "station": name,
            "command_type": body.get("command_type"),
            "received_at": datetime.now(timezone.utc).isoformat(),
        }

    @app.get("/health")
    async def health():
        return {"station": name, "status": "online"}

    return app


def run(name: str, port: int):
    uvicorn.run(create_station(name), host="0.0.0.0", port=port, log_level="warning")


if __name__ == "__main__":
    stations = [("Radio Station (RGS)", 20002), ("Optical Station (OGS)", 20003)]
    threads = [threading.Thread(target=run, args=s, daemon=True) for s in stations]
    for t in threads:
        t.start()
    print("Estaciones falsas en marcha: RGS :20002, OGS :20003. Ctrl+C para detenerlas.", flush=True)
    try:
        for t in threads:
            t.join()
    except KeyboardInterrupt:
        print("\nEstaciones detenidas.")
