
function obtenerUbicacion() {

    if (!navigator.geolocation) {
        alert("Tu navegador no permite obtener la ubicación.");
        return;
    }

    navigator.geolocation.getCurrentPosition(

        function(position) {

            const lat = position.coords.latitude;
            const lon = position.coords.longitude;

            document.getElementById("latitud").value = lat.toFixed(6);
            document.getElementById("longitud").value = lon.toFixed(6);

            alert("¡Ubicación obtenida correctamente!");

        },

        function(error) {

            alert("No se pudo obtener la ubicación. Comprueba los permisos del navegador.");

        },

        {
            enableHighAccuracy: true,
            timeout: 10000
        }
    );
}
