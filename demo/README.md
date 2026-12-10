# Demo JTI: "Controla el satélite TEIDESAT"

Demostración en vivo del **servidor central (GSCS)** y del **software de control de
misión (Fomalhaut)** trabajando juntos. Un simulador hace de satélite y dos estaciones
falsas hacen de antenas, de modo que los visitantes pueden enviar órdenes desde
Fomalhaut y ver al momento cómo reacciona el satélite.

 **Solo para demostraciones.** El simulador escribe datos inventados en la base de 
 datos y la opción `--clean` borra los mensajes de control existentes.



## Portátil nuevo: preparación la primera vez (con internet)

**1. Instalar**
- [Git](https://git-scm.com/download/win)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (en Windows activa **WSL 2** durante la instalación y reinicia)
- [Node.js 22 LTS](https://nodejs.org/)

Comprueba que los puertos **8000, 5432, 5433, 6379 y 20001** están libres. Si el portátil tiene un
PostgreSQL instalado, detén su servicio: usa el puerto 5432.

**2. Descargar los dos repositorios en sus ramas**
```powershell
git clone -b demo/jti2026 https://github.com/Teidesat/ground-stations-central-server.git
git clone -b feature/integracion-gscs https://github.com/Teidesat/Fomalhaut.git
```

**3. Construir y preparar el servidor** (en la carpeta `ground-stations-central-server`)
```powershell
docker compose up -d --build postgres timescaledb redis app
```
Espera hasta que `docker compose logs app --tail 5` muestre
`Starting development server at http://0.0.0.0:8000/`, y crea las tablas de TimescaleDB
(**imprescindible**: el arranque solo migra la base de datos principal):
```powershell
docker compose exec app python manage.py migrate --database=timescale
```

**4. Instalar las dependencias de Fomalhaut** (en la carpeta `Fomalhaut`)
```powershell
npm install
```

Con esto el portátil queda listo. A partir de aquí, sigue con la puesta en marcha.

## Antes de las jornadas (la noche anterior)

- Ramas correctas: servidor en `demo/jti2026`, Fomalhaut en `feature/integracion-gscs`.
- Haber hecho la preparación de "Portátil nuevo" (imágenes construidas, migraciones de
TimescaleDB y `npm install`). **El día de la demo no se usa `--build`.**
- Ensayo completo con el wifi desactivado siguiendo esta guía.
- Portátil: suspensión y bloqueo de pantalla desactivados.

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
| **Comunicaciones** | Servidor *Online*, enlace de radio *Active*, el enlace óptico se activa 2 min de cada 6 (pases del satélite). Con `--pass-events`, cada pase deja además eventos *LINK_ACQUIRED* / *LINK_LOST* en el historial |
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
| El simulador falla con *relation ... does not exist* | Faltan las tablas de TimescaleDB: `docker compose exec app python manage.py migrate --database=timescale` |
| El contenedor `app` se para nada más arrancar | Mira `docker compose logs app`. Si pone `/bin/sh^M` o *no such file*, `entrypoint.sh` tiene saltos de línea de Windows: vuelve a clonar el repositorio (el `.gitattributes` lo evita) |
| *port is already allocated* al arrancar | Otro programa usa ese puerto (por ejemplo, un PostgreSQL local en el 5432): deténlo |
