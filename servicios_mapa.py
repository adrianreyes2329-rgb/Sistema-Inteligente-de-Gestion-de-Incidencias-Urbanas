"""Servicios de mapa de ReportaPTY.

Convierte las incidencias en marcadores para Leaflet/OpenStreetMap y
valida coordenadas geográficas.
"""

COLORES_ESTADO = {
    "Pendiente": "red",
    "En proceso": "gold",
    "Resuelto": "green",
}
COLOR_POR_DEFECTO = "blue"

# Ciudad de Panamá: centro del mapa cuando aún no hay incidencias.
CENTRO_PANAMA = (8.9824, -79.5199)


def coordenadas_validas(latitud, longitud):
    """Indica si un par de coordenadas está en rangos geográficos válidos.

    Args:
        latitud: número entre -90 y 90.
        longitud: número entre -180 y 180.

    Returns:
        True si ambas coordenadas son válidas, False en caso contrario.
    """
    return -90 <= latitud <= 90 and -180 <= longitud <= 180


def color_para_estado(estado):
    """Devuelve el color del marcador según el estado de la incidencia.

    Args:
        estado: texto como "Pendiente", "En proceso" o "Resuelto".

    Returns:
        Nombre del color (rojo, amarillo o verde). Azul si el estado
        no se reconoce.
    """
    return COLORES_ESTADO.get(estado, COLOR_POR_DEFECTO)


def a_marcador(reporte):
    """Convierte una incidencia en un marcador para el mapa.

    Args:
        reporte: diccionario con los campos de la tabla reportes.

    Returns:
        Diccionario con posición, texto y color del marcador, o None si
        la incidencia no tiene coordenadas.
    """
    latitud = reporte.get("latitud")
    longitud = reporte.get("longitud")

    if latitud is None or longitud is None:
        return None

    return {
        "id": reporte["id"],
        "lat": latitud,
        "lng": longitud,
        "titulo": reporte["categoria"],
        "descripcion": reporte.get("descripcion", ""),
        "ubicacion": reporte.get("ubicacion", ""),
        "estado": reporte["estado"],
        "fecha": reporte.get("fecha", ""),
        "color": color_para_estado(reporte["estado"]),
    }


def reportes_a_marcadores(reportes):
    """Convierte una lista de incidencias en marcadores.

    Args:
        reportes: lista de diccionarios de incidencias.

    Returns:
        Lista de marcadores. Las incidencias sin coordenadas se omiten.
    """
    marcadores = [a_marcador(reporte) for reporte in reportes]
    return [marcador for marcador in marcadores if marcador is not None]


def calcular_centro(marcadores):
    """Calcula el centro del mapa a partir de los marcadores.

    Args:
        marcadores: lista de marcadores creados con a_marcador.

    Returns:
        Tupla (latitud, longitud) con el promedio de los marcadores, o el
        centro de la Ciudad de Panamá si no hay ninguno.
    """
    if not marcadores:
        return CENTRO_PANAMA

    latitud = sum(m["lat"] for m in marcadores) / len(marcadores)
    longitud = sum(m["lng"] for m in marcadores) / len(marcadores)
    return (latitud, longitud)
