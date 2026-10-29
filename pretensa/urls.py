from django.contrib import admin
from django.urls import include, path

from apps.reportes import views as reportes_views

urlpatterns = [
    path("", reportes_views.inicio, name="inicio"),
    path("admin/", admin.site.urls),
    path("cuentas/", include("apps.cuentas.urls")),
    path("catalogo/", include("apps.catalogo.urls")),
    path("pedidos/", include("apps.pedidos.urls")),
    path("produccion/", include("apps.produccion.urls")),
    path("inventario/", include("apps.inventario.urls")),
    path("reportes/", include("apps.reportes.urls")),
]

handler403 = "apps.reportes.views.prohibido"
