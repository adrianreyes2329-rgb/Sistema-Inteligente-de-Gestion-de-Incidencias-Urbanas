# ReportaPTY: Sistema Inteligente de Gestión de Incidencias Urbanas

Plataforma web participativa para reportar, ubicar en un mapa y dar seguimiento a problemas de la comunidad (baches, alumbrado, basura, fugas de agua). Incluye un panel de administración y una automatización no-code que notifica por correo, Slack o Telegram.

**Tecnologías:** Python 3, Flask, SQLite, Leaflet + OpenStreetMap, HTML/CSS/JavaScript, Make o Zapier (webhook).

---

## Estructura del proyecto

```
ComunidadActiva/
├── app.py                  # Configuración de Flask y rutas
├── gestor_datos.py         # SQLite, CRUD, filtros y resúmenes
├── servicios_mapa.py       # Marcadores, colores por estado y coordenadas
├── integracion_nocode.py   # Webhook hacia Make/Zapier
├── pruebas.py              # Pruebas de punta a punta
├── requirements.txt
├── database.db             # Se crea sola al iniciar (no se sube a Git)
├── static/
│   ├── style.css
│   ├── script.js
│   └── uploads/            # Fotos de las incidencias
└── templates/
    ├── index.html
    ├── reportar.html
    ├── mapa.html
    └── admin.html
```

## Cómo ejecutarlo

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
python app.py
```

Abrir <http://127.0.0.1:5000>.

## Pruebas

```bash
python -m unittest pruebas -v
```

---

## Semana 1: Investigación, diseño y modelado de datos

### Comparación de APIs de mapas

| | **Leaflet + OpenStreetMap** (elegida) | **Mapbox GL JS** |
|---|---|---|
| Costo | Gratis | Plan gratuito mensual; después se paga por uso |
| Límite gratuito | Sin cuota numérica oficial, pero el uso intensivo está prohibido sin permiso | 50 000 cargas de mapa al mes según su página de precios |
| Cuenta / clave | No necesita | Necesita cuenta y token de acceso |
| Integración con Python/JS | Muy simple: un `<script>` y `L.map(...)` | Simple, pero requiere configurar el token |
| Marcadores de colores | Con `L.circleMarker` o íconos propios | Con marcadores o capas de datos |
| Riesgo | Los servidores públicos de teselas pueden bloquear usos abusivos | Pasarse del límite genera cobros |

**Pros de Leaflet/OSM:** sin registro, sin claves, ligero, mucha documentación, ideal para un proyecto académico.
**Contras:** el servidor público de teselas es para uso moderado; para producción conviene un proveedor de teselas o uno propio.
**Pros de Mapbox:** mapas vectoriales con mejor aspecto y animaciones, geocodificación integrada.
**Contras:** requiere cuenta, el token no debe subirse a GitHub y hay costos al superar el plan gratuito.

**Decisión:** Leaflet + OpenStreetMap, por ser gratuito y no exigir claves. Se debe mantener la atribución "© OpenStreetMap contributors" visible en el mapa.

Fuentes (consultadas el 15/12/2026; los planes pueden cambiar):
- Precios de Mapbox: <https://www.mapbox.com/pricing/>
- Política de uso de teselas de OpenStreetMap: <https://operations.osmfoundation.org/policies/tiles/>

### Modelo de datos (SQLite)

**Tabla `reportes`**

| Campo | Tipo | Descripción |
|---|---|---|
| `id` | INTEGER, clave primaria | Identificador automático |
| `nombre` | TEXT | Nombre de quien reporta |
| `categoria` | TEXT | Baches, Alumbrado, Basura, Fugas de agua |
| `descripcion` | TEXT | Detalle del problema |
| `ubicacion` | TEXT | Dirección o referencia escrita |
| `latitud`, `longitud` | REAL | Coordenadas del mapa (opcionales) |
| `foto` | TEXT | Nombre del archivo en `static/uploads` |
| `estado` | TEXT | Pendiente, En proceso o Resuelto |
| `fecha` | TEXT | `dd/mm/aaaa hh:mm` |

**Persistencia elegida:** SQLite, porque los datos sobreviven al reiniciar la app, permite consultas SQL y no requiere instalar un servidor.

> El rol de usuario (Ciudadano / Administrador) no se guarda en base de datos: cualquier persona puede reportar y el panel `/admin` es para el personal. Si el profesor exige autenticación, se agrega una tabla `usuarios` con `id`, `nombre`, `correo` y `rol`.

### Wireframes

```
CIUDADANO: /reportar                    ADMINISTRADOR: /admin
+-----------------------------+         +-------------------------------------+
| ReportaPTY  Inicio Mapa ... |         | ReportaPTY  Inicio Mapa Admin       |
|-----------------------------|         |-------------------------------------|
| Nombre:      [___________]  |         | [Total] [Pendientes] [Resueltos]    |
| Categoría:   [Baches    v]  |         | Resumen por categoría y estado      |
| Descripción: [___________]  |         | Filtros: [Estado v] [Categoría v]   |
| Ubicación:   [___________]  |         |-------------------------------------|
| +-------------------------+ |         | #  Incidencia  Estado  [v][Guardar] |
| |   MAPA (clic = ubicar)  | |         | 3  Basura      Pend.   [v][Guardar]🗑|
| +-------------------------+ |         | 2  Bache       Resuel. [v][Guardar]🗑|
| Foto: [Elegir archivo]      |         +-------------------------------------+
| [ Enviar reporte ]          |
+-----------------------------+
```

---

## Semana 2: Backend y persistencia

- **Módulos independientes:** `gestor_datos.py`, `servicios_mapa.py`, `integracion_nocode.py` y `app.py`.
- **CRUD:** `crear_reporte`, `leer_reportes` / `obtener_reporte`, `actualizar_estado_reporte`, `eliminar_reporte`.
- **Filtros y búsquedas** con *list comprehensions* (`filtrar_reportes`, `contar_por_estado`) y **diccionarios anidados** (`agrupar_por_categoria`).
- **Sin la palabra reservada `global`:** todas las funciones reciben sus datos por parámetros y devuelven resultados con `return`.
- **Validaciones:** coordenadas en rango (latitud −90 a 90, longitud −180 a 180), campos obligatorios, estado válido, formato y tamaño de imagen.
- **Excepciones:** `KeyError` (campo faltante), `FileNotFoundError` (foto ya borrada), `sqlite3.Error` (convertida en `ErrorBaseDatos`) y `OSError` al guardar fotos.

## Semana 3: Interfaz y mapa

- Interfaz web responsive con Flask y plantillas Jinja.
- Mapa con marcadores de color según el estado: **rojo** = Pendiente, **amarillo** = En proceso, **verde** = Resuelto (`servicios_mapa.COLORES_ESTADO`, también disponible en `/api/marcadores`).
- Al hacer clic en el mapa del formulario se completan latitud y longitud.
- Pruebas de usabilidad: ver la lista de comprobación en la sección de pruebas manuales.

## Semana 4: Automatización no-code e integración

### Cuándo se envía el webhook

| Evento | Condición |
|---|---|
| `incidencia_critica` | Al crear una incidencia de categoría crítica (por defecto, "Fugas de agua"; se cambia en `CATEGORIAS_CRITICAS`) |
| `incidencia_resuelta` | Cuando el estado cambia a "Resuelto" |

El JSON enviado tiene este formato (no incluye el nombre del ciudadano):

```json
{
  "evento": "incidencia_critica",
  "id": 7,
  "categoria": "Fugas de agua",
  "estado": "Pendiente",
  "descripcion": "Tubo roto en la esquina",
  "ubicacion": "Calle 50",
  "latitud": 8.9824,
  "longitud": -79.5199,
  "fecha": "15/12/2026 15:40",
  "enlace_mapa": "https://www.openstreetmap.org/?mlat=8.9824&mlon=-79.5199"
}
```

### Configurar Make (o Zapier)

1. Crear una cuenta gratuita en Make (make.com) o Zapier.
2. Crear un escenario nuevo y agregar el módulo **Webhooks → Custom webhook**. Copiar la URL que genera.
3. Agregar un segundo módulo: **Gmail / Email**, **Slack** o **Telegram Bot**, y mapear los campos del JSON (`categoria`, `ubicacion`, `enlace_mapa`, etc.) al texto del mensaje.
4. Activar el escenario (en Make: "Run once" para la primera prueba).
5. Guardar la URL en una variable de entorno antes de iniciar la app:

```bash
# Windows (PowerShell)
$env:REPORTAPTY_WEBHOOK_URL = "https://hook.make.com/xxxxxxxx"
python app.py
```

Si la variable no existe, la app funciona igual y simplemente no envía notificaciones.

### Pruebas manuales de usabilidad

- [ ] Al hacer clic en el mapa del formulario se completan latitud y longitud.
- [ ] Un reporte nuevo aparece en el inicio, en el mapa y en el panel.
- [ ] El marcador cambia de color al cambiar el estado.
- [ ] Una coordenada inválida muestra un mensaje de error y no guarda el reporte.
- [ ] Al reiniciar la app los reportes siguen ahí.
- [ ] Un reporte de "Fugas de agua" llega a la notificación configurada.
- [ ] Al marcar "Resuelto" llega la segunda notificación.

---

## Requisitos técnicos del enunciado

| Requisito | Dónde se cumple |
|---|---|
| Funciones modulares, parámetros y retornos explícitos | `gestor_datos.py`, `servicios_mapa.py`, `integracion_nocode.py` |
| Prohibido usar `global` | Ningún archivo `.py` la contiene |
| Docstrings | Todas las funciones |
| Mapa funcional | Leaflet + OpenStreetMap en `/mapa` y en `/reportar` |
| Persistencia en disco | SQLite (`database.db`) |
| Componente no-code | Webhook a Make/Zapier (`integracion_nocode.py`) |
| Trabajo colaborativo | Repositorio de GitHub con commits de todos los integrantes |

## Trabajo en equipo (Git)

```bash
git init
git add .
git commit -m "Proyecto inicial ReportaPTY"
git branch -M main
git remote add origin https://github.com/USUARIO/reportapty.git
git push -u origin main
```

Sugerencia de división de roles: **frontend** (plantillas y CSS), **backend** (`gestor_datos.py`, rutas), **mapa** (`servicios_mapa.py`, Leaflet) y **no-code y documentación** (`integracion_nocode.py`, Make, README). Cada integrante trabaja en una rama (`git checkout -b feature/nombre`), hace commits frecuentes y abre un *pull request* hacia `main`.
