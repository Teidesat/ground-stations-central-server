# Demo JTI: "Controla el satélite TEIDESAT"

Demostración en vivo del **servidor central (GSCS)** y del **software de control de
misión (Fomalhaut)** trabajando juntos. Un simulador hace de satélite y dos estaciones
falsas hacen de antenas, de modo que los visitantes pueden enviar órdenes desde
Fomalhaut y ver al momento cómo reacciona el satélite.

> **Solo para demostraciones.** El simulador escribe datos inventados en la base de
> datos y la opción `--clean` borra los mensajes de control existentes.



## Antes de las jornadas (la noche anterior, con internet)

- [ ] Estar en la rama `demo/jti`.
- [ ] Construir y arrancar una vez el servidor (`docker compose up -d --build`) para que las
      imágenes de Docker queden descargadas. **El día de la demo no se usa `--build`.**
- [ ] Tener `node_modules` instalado en Fomalhaut (`npm install`). 
- [ ] Ensayo completo con el wifi desactivado siguiendo esta guía.
- [ ] Portátil: suspensión y bloqueo de pantalla desactivados.

## Puesta en marcha (sin internet)

Abre **cuatro terminales**. En las tres primeras, sitúate en la carpeta del servidor.

**1. Servidor central** (solo los contenedores que necesita la demo)
```powershell
docker compose up -d postgres timescaledb redis app
```
No se arrancan `celery` ni `flower`.

**2. Estaciones falsas** (se queda abierta)
```powershell
docker compose exec app python demo/fake_station.py
```

**3. Simulador del satélite** (se queda abierta, muestra lo que pasa en cada momento)
```powershell
docker compose exec app python manage.py simulate_satellite --clean
```
`--clean` deja la base de datos limpia para empezar la demo. Sin `--clean`, conserva lo anterior.

**4. Fomalhaut**, en la carpeta de Fomalhaut:
```powershell
npm run dev
```
Abre `http://localhost:20001/Fomalhaut`.

## Qué se ve sin hacer nada

| Pantalla | Qué ocurre |
|---|---|
| **Comunicaciones** | Servidor *Online*; enlace de radio *Active*; el enlace óptico se activa 2 min de cada 6 (pases del satélite). Con `--pass-events`, cada pase deja además eventos *LINK_ACQUIRED* / *LINK_LOST* en el historial |
| **Temperatura** | Las piezas oscilan suavemente (órbita día/noche) y el modelo 3D cambia de color |
| **Sensores** | Modo actual del satélite y todos los componentes en verde |
| **Logs** | Actividad del servidor en directo |

## El reto: "¿Te atreves a sobrecalentar el satélite?"

1. **Calentar.** En *Comunicaciones → Send Command*, elegir `THERMAL_CONTROL`.
   Los parámetros por defecto (`{"heater": "battery", "on": true}`) encienden el calentador
   de la batería. Otros valores de `heater`: `obc`, `lomoboard`, `payload`.
2. **Mirar.** En *Temperatura*, la pieza sube unos 3 °C cada 5 s. En unos 30 s pasa de 40 °C:
   - salta la alarma **OVERTEMP (CRITICAL)** en el historial,
   - en *Sensores*, el componente correspondiente pasa a **rojo** (batería → BMS, obc → OBC…).
3. **Salvar el satélite.** Enviar `CHANGE_MODE` con `{"mode": "SAFE"}`: se apagan los
   calentadores, el satélite entra en modo seguro y se enfría. Aparece *TEMP_NOMINAL* y el
   componente vuelve a verde.
4. **Volver a la normalidad.** `CHANGE_MODE` con `{"mode": "NOMINAL"}`.

Otros comandos que responden: `TAKE_PICTURE` (evento *IMAGE_CAPTURED*), `PAYLOAD_POWER`, y
cualquier otro (evento *COMMAND_EXECUTED*). Todos aparecen en el historial como **EXECUTED**.

## Qué se está enseñando

- **GSCS (servidor central):** recibe el comando de Fomalhaut, lo valida, lo reenvía a la
  estación, lo guarda en TimescaleDB y registra la operación en los logs (PostgreSQL).
- **Fomalhaut (control de misión):** consulta la API del GSCS cada 10 s y muestra en tiempo
  real la telemetría, el historial y el estado del satélite.

## Si algo falla

| Síntoma | Causa probable |
|---|---|
| Los comandos salen **FAILED** | Las estaciones falsas (terminal 2) no están en marcha |
| Los comandos se quedan en **SENT** | El simulador (terminal 3) no está en marcha |
| Comunicaciones dice **Offline** | El servidor no está arrancado (`docker compose ps`) |
| Pantallas vacías | Esperar unos segundos a que el simulador genere datos |
