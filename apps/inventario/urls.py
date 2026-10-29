from django.urls import path

from . import views

app_name = "inventario"
urlpatterns = [
    path("materia-prima/", views.insumos, name="insumos"),
    path("materia-prima/<int:pk>/", views.insumo, name="insumo"),
    path("ingreso/", views.ingreso, name="ingreso"),
    path("ajuste/", views.ajuste, name="ajuste"),
    path("ordenes-compra/", views.ordenes, name="ordenes"),
    path("abc-reorden/", views.abc, name="abc"),
    path("producto-terminado/", views.pt, name="pt"),
    path("patio/", views.patio, name="patio"),
]
