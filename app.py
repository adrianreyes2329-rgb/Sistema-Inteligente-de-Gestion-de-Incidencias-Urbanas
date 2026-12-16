"""ReportaPTY: plataforma participativa para reportar incidencias urbanas.

Este archivo solo contiene la configuración de Flask y las rutas.
La lógica está separada en tres módulos:
  * gestor_datos.py       -> SQLite, CRUD, filtros y resúmenes
  * servicios_mapa.py     -> marcadores, colores y coordenadas
  * integracion_nocode.py -> webhook hacia Make/Zapier
"""

import os
from datetime import datetime
from pathlib import Path

from flask import (
    Flask, render_template, request,
    redirect, url_for, flash, jsonify
)

from gestor_datos import (
    ESTADOS_VALIDOS, ErrorBaseDatos, inicializar_db, crear_reporte,
    leer_reportes, obtener_reporte, actualizar_estado_reporte,
    eliminar_reporte, eliminar_foto, filtrar_reportes,
    contar_por_estado, agrupar_por_categoria
)
from servicios_mapa import (
    COLORES_ESTADO, reportes_a_marcadores, calcular_centro
)
from integracion_nocode import (
    notificar_nuevo_reporte, notificar_cambio_estado
)

# ==========================================
# CONFIGURACION DE REPORTAPTY
# ==========================================

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "reportapty_clave_local_2026")

BASE_DIR = Path(__file__).resolve().parent

app.config["DATABASE"] = str(BASE_DIR / "database.db")
app.config["UPLOAD_FOLDER"] = str(BASE_DIR / "static" / "uploads")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}


def ruta_db():
    """Devuelve la ruta de la base de datos configurada en la app."""
    return Path(app.config["DATABASE"])


def carpeta_fotos():
    """Devuelve la carpeta donde se guardan las fotos de las incidencias."""
    return Path(app.config["UPLOAD_FOLDER"])


def allowed_file(filename):
    """Indica si el archivo tiene una extensión de imagen permitida.

    Args:
        filename: nombre del archivo subido.

    Returns:
        True si la extensión es png, jpg, jpeg o webp.
    """
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def generar_nombre_foto(filename):
    """Genera un nombre único para guardar una foto.

    Args:
        filename: nombre original del archivo (ya validado).

    Returns:
        Nombre con la fecha y hora actual y la extensión original.
    """
    extension = filename.rsplit(".", 1)[1].lower()
    return f"{datetime.now().strftime('%Y%m%d%H%M%S%f')}.{extension}"


# Crear la base de datos automáticamente
inicializar_db(ruta_db())

# ==========================================
# USUARIOS Y ROLES
# ==========================================

def acceso_requerido(rol=None):
    """Crea un decorador que exige sesión iniciada y, si se indica, un rol.

    Args:
        rol: rol necesario (por ejemplo ROL_ADMIN), o None para
            cualquier usuario con sesión.

    Returns:
        Decorador para aplicar a una ruta.
    """
    def decorador(vista):
        @wraps(vista)
        def envoltura(*args, **kwargs):
            if "id_usuario" not in session:
                flash("Inicia sesión para continuar.", "error")
                siguiente = request.path if request.method == "GET" else None
                return redirect(url_for("login", next=siguiente))
            if rol and session.get("rol") != rol:
                abort(403)
            return vista(*args, **kwargs)
        return envoltura
    return decorador


def destino_seguro(destino):
    """Evita redirigir a sitios externos después de iniciar sesión.

    Args:
        destino: ruta pedida por el usuario (parámetro next).

    Returns:
        La ruta si es interna; si no, la página de inicio.
    """
    if (destino and destino.startswith("/")
            and not destino.startswith("//") and "\\" not in destino):
        return destino
    return url_for("index")


@app.route("/registro", methods=["GET", "POST"])
def registro():
    """Crea una cuenta de ciudadano (el rol nunca viene del formulario)."""
    if request.method == "GET":
        return render_template("registro.html")

    clave = request.form.get("clave", "")

    if clave != request.form.get("confirmar", ""):
        flash("Las contraseñas no coinciden.", "error")
        return redirect(url_for("registro"))

    try:
        crear_usuario(
            ruta_db(),
            request.form.get("nombre", ""),
            request.form.get("correo", ""),
            clave,
        )
    except (ValueError, ErrorBaseDatos) as error:
        flash(str(error), "error")
        return redirect(url_for("registro"))

    flash("Cuenta creada. Ya puedes iniciar sesión.", "success")
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    """Inicia sesión y guarda id, nombre y rol del usuario."""
    if request.method == "GET":
        return render_template("login.html", siguiente=request.args.get("next", ""))

    usuario = autenticar(
        ruta_db(), request.form.get("correo", ""), request.form.get("clave", "")
    )

    if usuario is None:
        flash("Correo o contraseña incorrectos.", "error")
        return redirect(url_for("login"))

    session.clear()
    session.update(
        id_usuario=usuario["id"], nombre=usuario["nombre"], rol=usuario["rol"]
    )
    return redirect(destino_seguro(request.form.get("siguiente")))


@app.route("/salir")
def cerrar_sesion():
    """Cierra la sesión del usuario."""
    session.clear()
    flash("Sesión cerrada.", "success")
    return redirect(url_for("index"))

# ==========================================
# PAGINA PRINCIPAL
# ==========================================

@app.route("/")
def index():
    """Muestra el inicio con estadísticas y los 5 reportes más recientes."""
    reportes = leer_reportes(ruta_db())
    conteo = contar_por_estado(reportes)

    return render_template(
        "index.html",
        total=len(reportes),
        pendientes=conteo["Pendiente"],
        resueltos=conteo["Resuelto"],
        recientes=reportes[:5]
    )


# ==========================================
# REGISTRAR INCIDENCIAS
# ==========================================

@app.route("/reportar", methods=["GET", "POST"])
def reportar():
    """Muestra el formulario y registra la incidencia enviada."""
    if request.method == "GET":
        return render_template("reportar.html")

    datos = {
        "nombre": request.form.get("nombre", ""),
        "categoria": request.form.get("categoria", ""),
        "descripcion": request.form.get("descripcion", ""),
        "ubicacion": request.form.get("ubicacion", ""),
        "latitud": request.form.get("latitud") or None,
        "longitud": request.form.get("longitud") or None,
    }

    # Procesar fotografia
    foto = request.files.get("foto")
    nombre_foto = None

    if foto and foto.filename:
        if not allowed_file(foto.filename):
            flash("Formato de imagen no permitido.", "error")
            return redirect(url_for("reportar"))

        nombre_foto = generar_nombre_foto(foto.filename)

        try:
            foto.save(carpeta_fotos() / nombre_foto)
        except OSError:
            flash("No se pudo guardar la imagen. Intenta de nuevo.", "error")
            return redirect(url_for("reportar"))

        datos["foto"] = nombre_foto

    # Guardar reporte en SQLite
    try:
        nuevo_id = crear_reporte(ruta_db(), datos)
    except (ValueError, ErrorBaseDatos) as error:
        eliminar_foto(carpeta_fotos(), nombre_foto)
        flash(str(error), "error")
        return redirect(url_for("reportar"))

    # Webhook no-code (solo se envía si la incidencia es crítica)
    notificar_nuevo_reporte(obtener_reporte(ruta_db(), nuevo_id))

    flash("¡Tu reporte fue registrado correctamente!", "success")
    return redirect(url_for("index"))


# ==========================================
# MAPA DE INCIDENCIAS
# ==========================================

@app.route("/mapa")
def mapa():
    """Muestra el mapa con las incidencias que tienen coordenadas."""
    reportes = [
        reporte for reporte in leer_reportes(ruta_db())
        if reporte["latitud"] is not None and reporte["longitud"] is not None
    ]
    marcadores = reportes_a_marcadores(reportes)

    return render_template(
        "mapa.html",
        reportes=reportes,
        marcadores=marcadores,
        centro=calcular_centro(marcadores),
        colores=COLORES_ESTADO
    )


@app.route("/api/marcadores")
def api_marcadores():
    """Devuelve en JSON los marcadores del mapa (con su color por estado)."""
    return jsonify(reportes_a_marcadores(leer_reportes(ruta_db())))


# ==========================================
# PANEL ADMINISTRATIVO
# ==========================================

@app.route("/admin")
def admin():
    """Muestra el panel de administración con filtros por estado y categoría."""
    filtro_estado = request.args.get("estado", "")
    filtro_categoria = request.args.get("categoria", "")

    todos = leer_reportes(ruta_db())
    conteo = contar_por_estado(todos)

    return render_template(
        "admin.html",
        reportes=filtrar_reportes(todos, filtro_estado, filtro_categoria),
        total=len(todos),
        pendientes=conteo["Pendiente"],
        proceso=conteo["En proceso"],
        resueltos=conteo["Resuelto"],
        estados=ESTADOS_VALIDOS,
        categorias=sorted({reporte["categoria"] for reporte in todos}),
        resumen=agrupar_por_categoria(todos),
        filtro_estado=filtro_estado,
        filtro_categoria=filtro_categoria
    )


# ==========================================
# ACTUALIZAR ESTADO DE UNA INCIDENCIA
# ==========================================

@app.route("/actualizar_estado/<int:id>", methods=["POST"])
def actualizar_estado(id):
    """Cambia el estado de una incidencia y avisa al webhook si se resolvió."""
    nuevo_estado = request.form.get("estado")

    try:
        actualizado = actualizar_estado_reporte(ruta_db(), id, nuevo_estado)
    except (ValueError, ErrorBaseDatos) as error:
        flash(str(error), "error")
        return redirect(url_for("admin"))

    if not actualizado:
        flash("El reporte no existe.", "error")
        return redirect(url_for("admin"))

    notificar_cambio_estado(obtener_reporte(ruta_db(), id))

    flash("Estado del reporte actualizado correctamente.", "success")
    return redirect(url_for("admin"))


# ==========================================
# ELIMINAR UNA INCIDENCIA
# ==========================================

@app.route("/eliminar/<int:id>", methods=["POST"])
def eliminar(id):
    """Elimina una incidencia y su foto (si tenía)."""
    try:
        reporte = obtener_reporte(ruta_db(), id)

        if reporte is None or not eliminar_reporte(ruta_db(), id):
            flash("El reporte no existe.", "error")
            return redirect(url_for("admin"))
    except ErrorBaseDatos as error:
        flash(str(error), "error")
        return redirect(url_for("admin"))

    eliminar_foto(carpeta_fotos(), reporte.get("foto"))

    flash("Reporte eliminado correctamente.", "success")
    return redirect(url_for("admin"))


# ==========================================
# MANEJO DE ERRORES
# ==========================================

@app.errorhandler(404)
def pagina_no_encontrada(error):
    """Respuesta cuando la página pedida no existe."""
    return "Pagina no encontrada - ReportaPTY", 404


@app.errorhandler(413)
def archivo_muy_grande(error):
    """Respuesta cuando la imagen supera el tamaño máximo permitido."""
    flash("La imagen supera el tamaño máximo de 5 MB.", "error")
    return redirect(url_for("reportar"))


@app.errorhandler(ErrorBaseDatos)
def error_base_datos(error):
    """Respuesta cuando falla una consulta a la base de datos."""
    return "Error en la base de datos - ReportaPTY", 500


# ==========================================
# INICIAR SERVIDOR
# ==========================================

if __name__ == "__main__":
    app.run(debug=True)

from functools import wraps

from flask import (
    Flask, render_template, request,
    redirect, url_for, flash, jsonify, session, abort
)
from gestor_usuarios import (
    ROL_ADMIN, inicializar_usuarios, crear_usuario, autenticar
)