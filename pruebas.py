"""Pruebas de punta a punta de ReportaPTY (semana 4).

Ejecutar desde la carpeta del proyecto con:
    python -m unittest pruebas -v

Cada prueba usa una base de datos y una carpeta de fotos temporales,
así que no toca los datos reales de la aplicación.
"""

import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import app as aplicacion
import integracion_nocode
from gestor_datos import (
    inicializar_db, leer_reportes, crear_reporte, filtrar_reportes,
    agrupar_por_categoria, contar_por_estado, validar_coordenadas
)
from servicios_mapa import (
    coordenadas_validas, color_para_estado, reportes_a_marcadores,
    calcular_centro, CENTRO_PANAMA
)

DATOS_VALIDOS = {
    "nombre": "Ana Pérez",
    "categoria": "Baches",
    "descripcion": "Hueco grande frente a la escuela",
    "ubicacion": "Calle 50, Ciudad de Panamá",
    "latitud": "8.9824",
    "longitud": "-79.5199",
}


class PruebasBase(unittest.TestCase):
    """Prepara una base de datos temporal y un cliente de pruebas."""

    def setUp(self):
        self.carpeta = tempfile.TemporaryDirectory()
        base = Path(self.carpeta.name)
        self.ruta_db = base / "prueba.db"
        self.fotos = base / "uploads"
        self.fotos.mkdir()

        aplicacion.app.config.update(
            TESTING=True,
            DATABASE=str(self.ruta_db),
            UPLOAD_FOLDER=str(self.fotos),
        )
        inicializar_db(self.ruta_db)
        self.cliente = aplicacion.app.test_client()

        # Sin URL de webhook no se envía nada a internet
        self.entorno = mock.patch.dict(os.environ, {}, clear=False)
        self.entorno.start()
        os.environ.pop(integracion_nocode.VARIABLE_WEBHOOK, None)

    def tearDown(self):
        self.entorno.stop()
        self.carpeta.cleanup()

    def reportar(self, **cambios):
        """Envía el formulario de reporte con datos válidos modificados."""
        datos = {**DATOS_VALIDOS, **cambios}
        return self.cliente.post("/reportar", data=datos)


class PruebasRegistro(PruebasBase):
    """Registro de incidencias y validaciones."""

    def test_reporte_valido_se_guarda_como_pendiente(self):
        respuesta = self.reportar()
        reportes = leer_reportes(self.ruta_db)

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(len(reportes), 1)
        self.assertEqual(reportes[0]["estado"], "Pendiente")

    def test_coordenadas_fuera_de_rango_se_rechazan(self):
        self.reportar(latitud="95")
        self.reportar(longitud="-200")

        self.assertEqual(leer_reportes(self.ruta_db), [])

    def test_coordenadas_no_numericas_se_rechazan(self):
        self.reportar(latitud="abc")

        self.assertEqual(leer_reportes(self.ruta_db), [])

    def test_campo_obligatorio_vacio_se_rechaza(self):
        self.reportar(descripcion="   ")

        self.assertEqual(leer_reportes(self.ruta_db), [])

    def test_reporte_sin_coordenadas_es_valido(self):
        self.reportar(latitud="", longitud="")
        reportes = leer_reportes(self.ruta_db)

        self.assertEqual(len(reportes), 1)
        self.assertIsNone(reportes[0]["latitud"])

    def test_falta_un_campo_lanza_value_error_por_key_error(self):
        with self.assertRaises(ValueError):
            crear_reporte(self.ruta_db, {"nombre": "Solo nombre"})

    def test_formato_de_foto_no_permitido(self):
        datos = {**DATOS_VALIDOS, "foto": (io.BytesIO(b"x"), "virus.exe")}
        self.cliente.post("/reportar", data=datos)

        self.assertEqual(leer_reportes(self.ruta_db), [])

    def test_foto_se_guarda_y_se_borra_con_el_reporte(self):
        datos = {**DATOS_VALIDOS, "foto": (io.BytesIO(b"imagen"), "bache.png")}
        self.cliente.post("/reportar", data=datos)
        reporte = leer_reportes(self.ruta_db)[0]

        self.assertTrue((self.fotos / reporte["foto"]).exists())

        self.cliente.post(f"/eliminar/{reporte['id']}")

        self.assertFalse((self.fotos / reporte["foto"]).exists())


class PruebasAdministracion(PruebasBase):
    """Panel de administración: estados, eliminación y filtros."""

    def test_actualizar_estado(self):
        self.reportar()
        id_reporte = leer_reportes(self.ruta_db)[0]["id"]

        self.cliente.post(
            f"/actualizar_estado/{id_reporte}", data={"estado": "En proceso"}
        )

        self.assertEqual(leer_reportes(self.ruta_db)[0]["estado"], "En proceso")

    def test_estado_invalido_no_cambia_nada(self):
        self.reportar()
        id_reporte = leer_reportes(self.ruta_db)[0]["id"]

        self.cliente.post(
            f"/actualizar_estado/{id_reporte}", data={"estado": "Inventado"}
        )

        self.assertEqual(leer_reportes(self.ruta_db)[0]["estado"], "Pendiente")

    def test_eliminar_reporte(self):
        self.reportar()
        id_reporte = leer_reportes(self.ruta_db)[0]["id"]

        self.cliente.post(f"/eliminar/{id_reporte}")

        self.assertEqual(leer_reportes(self.ruta_db), [])

    def test_eliminar_reporte_inexistente_no_falla(self):
        respuesta = self.cliente.post("/eliminar/999")

        self.assertEqual(respuesta.status_code, 302)

    def test_panel_admin_carga_y_filtra(self):
        self.reportar(categoria="Baches")
        self.reportar(categoria="Basura")

        todos = self.cliente.get("/admin")
        solo_basura = self.cliente.get("/admin?categoria=Basura")

        self.assertEqual(todos.status_code, 200)
        self.assertIn(b"Mostrando 2 de 2", todos.data)
        self.assertIn(b"Mostrando 1 de 2", solo_basura.data)

    def test_api_marcadores_devuelve_color_por_estado(self):
        self.reportar()
        id_reporte = leer_reportes(self.ruta_db)[0]["id"]
        self.cliente.post(
            f"/actualizar_estado/{id_reporte}", data={"estado": "Resuelto"}
        )

        marcadores = self.cliente.get("/api/marcadores").get_json()

        self.assertEqual(len(marcadores), 1)
        self.assertEqual(marcadores[0]["color"], "green")


class PruebasWebhook(PruebasBase):
    """El webhook solo se dispara en los casos del enunciado."""

    def setUp(self):
        super().setUp()
        os.environ[integracion_nocode.VARIABLE_WEBHOOK] = "https://ejemplo.test/hook"

    def respuesta_exitosa(self):
        """Crea una respuesta falsa de urlopen con código 200."""
        falsa = mock.MagicMock()
        falsa.__enter__.return_value.status = 200
        return falsa

    def test_incidencia_critica_envia_webhook(self):
        with mock.patch(
            "integracion_nocode.urllib.request.urlopen",
            return_value=self.respuesta_exitosa(),
        ) as urlopen:
            self.reportar(categoria="Fugas de agua")

        self.assertEqual(urlopen.call_count, 1)

    def test_incidencia_normal_no_envia_webhook(self):
        with mock.patch("integracion_nocode.urllib.request.urlopen") as urlopen:
            self.reportar(categoria="Baches")

        urlopen.assert_not_called()

    def test_resuelto_envia_webhook_y_en_proceso_no(self):
        self.reportar(categoria="Baches")
        id_reporte = leer_reportes(self.ruta_db)[0]["id"]

        with mock.patch(
            "integracion_nocode.urllib.request.urlopen",
            return_value=self.respuesta_exitosa(),
        ) as urlopen:
            self.cliente.post(
                f"/actualizar_estado/{id_reporte}", data={"estado": "En proceso"}
            )
            self.assertEqual(urlopen.call_count, 0)

            self.cliente.post(
                f"/actualizar_estado/{id_reporte}", data={"estado": "Resuelto"}
            )
            self.assertEqual(urlopen.call_count, 1)

    def test_si_el_webhook_falla_la_app_sigue_funcionando(self):
        with mock.patch(
            "integracion_nocode.urllib.request.urlopen",
            side_effect=TimeoutError(),
        ):
            respuesta = self.reportar(categoria="Fugas de agua")

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(len(leer_reportes(self.ruta_db)), 1)

    def test_payload_no_incluye_el_nombre_del_ciudadano(self):
        reporte = {
            "id": 1, "nombre": "Ana", "categoria": "Fugas de agua",
            "estado": "Pendiente", "descripcion": "x", "ubicacion": "y",
            "latitud": 8.9, "longitud": -79.5, "fecha": "15/12/2026 10:00",
        }
        payload = integracion_nocode.construir_payload(reporte, "incidencia_critica")

        self.assertNotIn("nombre", payload)
        self.assertEqual(payload["evento"], "incidencia_critica")

    def test_sin_url_configurada_no_envia(self):
        os.environ.pop(integracion_nocode.VARIABLE_WEBHOOK)

        self.assertFalse(integracion_nocode.enviar_webhook({"a": 1}))


class PruebasFunciones(unittest.TestCase):
    """Pruebas unitarias de funciones puras."""

    REPORTES = [
        {"id": 1, "categoria": "Baches", "estado": "Pendiente"},
        {"id": 2, "categoria": "Baches", "estado": "Resuelto"},
        {"id": 3, "categoria": "Basura", "estado": "Pendiente"},
    ]

    def test_filtrar_reportes(self):
        self.assertEqual(len(filtrar_reportes(self.REPORTES)), 3)
        self.assertEqual(len(filtrar_reportes(self.REPORTES, estado="Pendiente")), 2)
        self.assertEqual(
            len(filtrar_reportes(self.REPORTES, "Pendiente", "Basura")), 1
        )

    def test_contar_por_estado(self):
        self.assertEqual(
            contar_por_estado(self.REPORTES),
            {"Pendiente": 2, "En proceso": 0, "Resuelto": 1},
        )

    def test_agrupar_por_categoria_usa_diccionarios_anidados(self):
        resumen = agrupar_por_categoria(self.REPORTES)

        self.assertEqual(resumen["Baches"]["Pendiente"], 1)
        self.assertEqual(resumen["Baches"]["Resuelto"], 1)
        self.assertEqual(resumen["Basura"]["En proceso"], 0)

    def test_validar_coordenadas(self):
        self.assertEqual(validar_coordenadas("8.9", "-79.5"), (8.9, -79.5))
        self.assertEqual(validar_coordenadas("", None), (None, None))

        for latitud, longitud in [("91", "0"), ("0", "181"), ("x", "0"), ("5", "")]:
            with self.assertRaises(ValueError):
                validar_coordenadas(latitud, longitud)

    def test_coordenadas_validas_en_los_limites(self):
        self.assertTrue(coordenadas_validas(90, 180))
        self.assertTrue(coordenadas_validas(-90, -180))
        self.assertFalse(coordenadas_validas(90.1, 0))

    def test_colores_por_estado(self):
        self.assertEqual(color_para_estado("Pendiente"), "red")
        self.assertEqual(color_para_estado("En proceso"), "gold")
        self.assertEqual(color_para_estado("Resuelto"), "green")
        self.assertEqual(color_para_estado("Otro"), "blue")

    def test_marcadores_omiten_reportes_sin_coordenadas(self):
        reportes = [
            {"id": 1, "categoria": "Baches", "estado": "Pendiente",
             "latitud": 8.9, "longitud": -79.5},
            {"id": 2, "categoria": "Basura", "estado": "Pendiente",
             "latitud": None, "longitud": None},
        ]

        self.assertEqual(len(reportes_a_marcadores(reportes)), 1)

    def test_centro_del_mapa_sin_marcadores(self):
        self.assertEqual(calcular_centro([]), CENTRO_PANAMA)


if __name__ == "__main__":
    unittest.main()
