"""Capa de datos de ReportaPTY.

Contiene el acceso a SQLite, las operaciones CRUD de incidencias y las
funciones de filtrado y resumen que usa el panel administrativo.
Ninguna función depende de variables compartidas: todo entra por
parámetros y sale por retornos explícitos.
"""

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from servicios_mapa import coordenadas_validas

ESTADOS_VALIDOS = ["Pendiente", "En proceso", "Resuelto"]
CAMPOS_OBLIGATORIOS = ("nombre", "categoria", "descripcion", "ubicacion")


class ErrorBaseDatos(Exception):
    """Se lanza cuando una operación sobre SQLite falla."""


# ==========================================
# CONEXION E INICIALIZACION
# ==========================================

def obtener_conexion(ruta_db):
    """Abre una conexión a SQLite que devuelve filas accesibles por nombre.

    Args:
        ruta_db: ruta del archivo de la base de datos.

    Returns:
        Conexión de sqlite3 con row_factory configurado.
    """
    conexion = sqlite3.connect(ruta_db)
    conexion.row_factory = sqlite3.Row
    return conexion


def inicializar_db(ruta_db):
    """Crea la tabla de reportes y agrega id_usuario si falta.

    Args:
        ruta_db: ruta del archivo de la base de datos.

    Raises:
        ErrorBaseDatos: si SQLite no puede crear o modificar la tabla.
    """
    try:
        with closing(obtener_conexion(ruta_db)) as conexion, conexion:
            conexion.execute("""
                CREATE TABLE IF NOT EXISTS reportes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nombre TEXT NOT NULL,
                    categoria TEXT NOT NULL,
                    descripcion TEXT NOT NULL,
                    ubicacion TEXT NOT NULL,
                    latitud REAL,
                    longitud REAL,
                    foto TEXT,
                    estado TEXT DEFAULT 'Pendiente',
                    fecha TEXT NOT NULL,
                    id_usuario INTEGER
                )
            """)
            columnas = [
                fila["name"]
                for fila in conexion.execute("PRAGMA table_info(reportes)")
            ]
            if "id_usuario" not in columnas:
                conexion.execute(
                    "ALTER TABLE reportes ADD COLUMN id_usuario INTEGER"
                )
    except sqlite3.Error as error:
        raise ErrorBaseDatos("No se pudo inicializar la base de datos.") from error

inicializar_usuarios(ruta_db())

# ==========================================
# VALIDACIONES
# ==========================================

def validar_coordenadas(latitud, longitud):
    """Valida y convierte un par de coordenadas.

    Args:
        latitud: texto o número, o None/"" si no se indicó.
        longitud: texto o número, o None/"" si no se indicó.

    Returns:
        Tupla (latitud, longitud) como float, o (None, None) si ambas
        están vacías.

    Raises:
        ValueError: si falta una de las dos, no son números o están
            fuera de rango.
    """
    latitud_vacia = latitud in (None, "")
    longitud_vacia = longitud in (None, "")

    if latitud_vacia and longitud_vacia:
        return None, None

    if latitud_vacia or longitud_vacia:
        raise ValueError("Debes indicar latitud y longitud juntas.")

    try:
        latitud = float(latitud)
        longitud = float(longitud)
    except (TypeError, ValueError) as error:
        raise ValueError("Las coordenadas deben ser números.") from error

    if not coordenadas_validas(latitud, longitud):
        raise ValueError("Las coordenadas ingresadas no son validas.")

    return latitud, longitud


# ==========================================
# CRUD
# ==========================================

def crear_reporte(ruta_db, datos):
    """Registra una nueva incidencia con estado "Pendiente".

    Args:
        ruta_db: ruta del archivo de la base de datos.
        datos: diccionario con nombre, categoria, descripcion y
            ubicacion (obligatorios), y latitud, longitud y foto
            (opcionales).

    Returns:
        El id de la incidencia creada.

    Raises:
        ValueError: si falta un campo, está vacío o las coordenadas no
            son válidas.
        ErrorBaseDatos: si SQLite no puede guardar el reporte.
    """
    try:
        valores = {
            campo: str(datos[campo]).strip() for campo in CAMPOS_OBLIGATORIOS
        }
    except KeyError as error:
        raise ValueError(f"Falta el campo obligatorio: {error.args[0]}") from error

    if not all(valores.values()):
        raise ValueError("Por favor completa todos los campos obligatorios.")

    latitud, longitud = validar_coordenadas(
        datos.get("latitud"), datos.get("longitud")
    )
    fecha = datetime.now().strftime("%d/%m/%Y %H:%M")

    try:
        with closing(obtener_conexion(ruta_db)) as conexion, conexion:
            cursor = conexion.execute(
                """
                INSERT INTO reportes
                (nombre, categoria, descripcion, ubicacion,
                 latitud, longitud, foto, estado, fecha)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    valores["nombre"],
                    valores["categoria"],
                    valores["descripcion"],
                    valores["ubicacion"],
                    latitud,
                    longitud,
                    datos.get("foto"),
                    "Pendiente",
                    fecha,
                ),
            )
            return cursor.lastrowid
    except sqlite3.Error as error:
        raise ErrorBaseDatos("No se pudo guardar el reporte.") from error


def leer_reportes(ruta_db):
    """Lee todas las incidencias, de la más reciente a la más antigua.

    Args:
        ruta_db: ruta del archivo de la base de datos.

    Returns:
        Lista de diccionarios, uno por incidencia.

    Raises:
        ErrorBaseDatos: si SQLite no puede leer los reportes.
    """
    try:
        with closing(obtener_conexion(ruta_db)) as conexion:
            filas = conexion.execute(
                "SELECT * FROM reportes ORDER BY id DESC"
            ).fetchall()
    except sqlite3.Error as error:
        raise ErrorBaseDatos("No se pudieron leer los reportes.") from error

    return [dict(fila) for fila in filas]


def obtener_reporte(ruta_db, id_reporte):
    """Busca una incidencia por su id.

    Args:
        ruta_db: ruta del archivo de la base de datos.
        id_reporte: id de la incidencia.

    Returns:
        Diccionario con la incidencia, o None si no existe.

    Raises:
        ErrorBaseDatos: si SQLite no puede hacer la consulta.
    """
    try:
        with closing(obtener_conexion(ruta_db)) as conexion:
            fila = conexion.execute(
                "SELECT * FROM reportes WHERE id = ?", (id_reporte,)
            ).fetchone()
    except sqlite3.Error as error:
        raise ErrorBaseDatos("No se pudo consultar el reporte.") from error

    return dict(fila) if fila else None


def actualizar_estado_reporte(ruta_db, id_reporte, nuevo_estado):
    """Cambia el estado de una incidencia.

    Args:
        ruta_db: ruta del archivo de la base de datos.
        id_reporte: id de la incidencia.
        nuevo_estado: uno de ESTADOS_VALIDOS.

    Returns:
        True si se actualizó, False si no existe esa incidencia.

    Raises:
        ValueError: si el estado no es válido.
        ErrorBaseDatos: si SQLite no puede actualizar el reporte.
    """
    if nuevo_estado not in ESTADOS_VALIDOS:
        raise ValueError("Estado no valido.")

    try:
        with closing(obtener_conexion(ruta_db)) as conexion, conexion:
            cursor = conexion.execute(
                "UPDATE reportes SET estado = ? WHERE id = ?",
                (nuevo_estado, id_reporte),
            )
            return cursor.rowcount > 0
    except sqlite3.Error as error:
        raise ErrorBaseDatos("No se pudo actualizar el estado.") from error


def eliminar_reporte(ruta_db, id_reporte):
    """Elimina una incidencia de la base de datos.

    Args:
        ruta_db: ruta del archivo de la base de datos.
        id_reporte: id de la incidencia.

    Returns:
        True si se eliminó, False si no existe esa incidencia.

    Raises:
        ErrorBaseDatos: si SQLite no puede eliminar el reporte.
    """
    try:
        with closing(obtener_conexion(ruta_db)) as conexion, conexion:
            cursor = conexion.execute(
                "DELETE FROM reportes WHERE id = ?", (id_reporte,)
            )
            return cursor.rowcount > 0
    except sqlite3.Error as error:
        raise ErrorBaseDatos("No se pudo eliminar el reporte.") from error


def eliminar_foto(carpeta, nombre_foto):
    """Borra del disco la foto de una incidencia.

    Args:
        carpeta: carpeta donde se guardan las fotos.
        nombre_foto: nombre del archivo, o None si no tiene foto.

    Returns:
        True si se borró el archivo, False si no había foto o el archivo
        ya no existía.
    """
    if not nombre_foto:
        return False

    try:
        (Path(carpeta) / nombre_foto).unlink()
    except FileNotFoundError:
        return False

    return True


# ==========================================
# FILTROS Y RESUMENES
# ==========================================

def filtrar_reportes(reportes, estado="", categoria=""):
    """Filtra incidencias por estado y/o categoría.

    Args:
        reportes: lista de diccionarios de incidencias.
        estado: estado exacto, o "" para no filtrar por estado.
        categoria: categoría exacta, o "" para no filtrar por categoría.

    Returns:
        Nueva lista con las incidencias que cumplen ambos filtros.
    """
    return [
        reporte
        for reporte in reportes
        if (not estado or reporte["estado"] == estado)
        and (not categoria or reporte["categoria"] == categoria)
    ]


def contar_por_estado(reportes):
    """Cuenta cuántas incidencias hay en cada estado.

    Args:
        reportes: lista de diccionarios de incidencias.

    Returns:
        Diccionario {estado: cantidad} con todos los estados válidos.
    """
    return {
        estado: len([r for r in reportes if r["estado"] == estado])
        for estado in ESTADOS_VALIDOS
    }


def agrupar_por_categoria(reportes):
    """Resume las incidencias por categoría y estado.

    Args:
        reportes: lista de diccionarios de incidencias.

    Returns:
        Diccionario anidado {categoria: {estado: cantidad}}.
    """
    resumen = {}

    for reporte in reportes:
        por_estado = resumen.setdefault(
            reporte["categoria"], {estado: 0 for estado in ESTADOS_VALIDOS}
        )
        por_estado[reporte["estado"]] = por_estado.get(reporte["estado"], 0) + 1

    return resumen
