"""Integración no-code de ReportaPTY (Make, Zapier o Webhook externo).

Envía un JSON por HTTP POST a un webhook cuando:
  * se registra una incidencia crítica, o
  * una incidencia cambia a "Resuelto".

La URL del webhook se lee de la variable de entorno
REPORTAPTY_WEBHOOK_URL. Si no está definida, las notificaciones se
omiten y la aplicación sigue funcionando normalmente.
"""

import json
import os
import urllib.error
import urllib.request

VARIABLE_WEBHOOK = "REPORTAPTY_WEBHOOK_URL"

# Categorías que se consideran críticas y se notifican al crearse.
CATEGORIAS_CRITICAS = ("fugas de agua",)


def es_incidencia_critica(reporte):
    """Indica si una incidencia debe notificarse apenas se crea.

    Args:
        reporte: diccionario de la incidencia.

    Returns:
        True si su categoría está en CATEGORIAS_CRITICAS.
    """
    return reporte["categoria"].strip().lower() in CATEGORIAS_CRITICAS


def construir_payload(reporte, evento):
    """Arma el JSON que se envía al webhook.

    No incluye el nombre de quien reportó, para no compartir datos
    personales con servicios externos.

    Args:
        reporte: diccionario de la incidencia.
        evento: texto que describe qué pasó, por ejemplo
            "incidencia_critica" o "incidencia_resuelta".

    Returns:
        Diccionario listo para convertir a JSON.
    """
    latitud = reporte.get("latitud")
    longitud = reporte.get("longitud")
    enlace_mapa = None

    if latitud is not None and longitud is not None:
        enlace_mapa = f"https://www.openstreetmap.org/?mlat={latitud}&mlon={longitud}"

    return {
        "evento": evento,
        "id": reporte["id"],
        "categoria": reporte["categoria"],
        "estado": reporte["estado"],
        "descripcion": reporte.get("descripcion", ""),
        "ubicacion": reporte.get("ubicacion", ""),
        "latitud": latitud,
        "longitud": longitud,
        "fecha": reporte.get("fecha", ""),
        "enlace_mapa": enlace_mapa,
    }


def enviar_webhook(payload, url=None, tiempo_espera=5):
    """Envía un payload JSON al webhook por POST.

    Args:
        payload: diccionario que se enviará como JSON.
        url: URL del webhook. Si es None se usa la variable de entorno.
        tiempo_espera: segundos máximos de espera.

    Returns:
        True si el servicio respondió con éxito. False si no hay URL
        configurada o si el envío falló (nunca lanza excepciones).
    """
    destino = url or os.environ.get(VARIABLE_WEBHOOK)

    if not destino:
        return False

    peticion = urllib.request.Request(
        destino,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(peticion, timeout=tiempo_espera) as respuesta:
            return 200 <= respuesta.status < 300
    except (urllib.error.URLError, TimeoutError, ValueError):
        return False


def notificar_nuevo_reporte(reporte, url=None):
    """Notifica una incidencia nueva, solo si es crítica.

    Args:
        reporte: diccionario de la incidencia recién creada.
        url: URL del webhook (opcional).

    Returns:
        True si se envió la notificación, False en cualquier otro caso.
    """
    if not es_incidencia_critica(reporte):
        return False

    return enviar_webhook(construir_payload(reporte, "incidencia_critica"), url)


def notificar_cambio_estado(reporte, url=None):
    """Notifica un cambio de estado, solo si la incidencia quedó resuelta.

    Args:
        reporte: diccionario de la incidencia ya actualizada.
        url: URL del webhook (opcional).

    Returns:
        True si se envió la notificación, False en cualquier otro caso.
    """
    if reporte["estado"] != "Resuelto":
        return False

    return enviar_webhook(construir_payload(reporte, "incidencia_resuelta"), url)
