from django.urls import path

from . import views

app_name = "pedidos"
urlpatterns = [
    path("", views.lista, name="lista"),
    path("nuevo/", views.crear, name="crear"),
    path("<int:pk>/", views.detalle, name="detalle"),
    path("<int:pk>/editar/", views.crear, name="editar"),
    path("capacidad/", views.capacidad, name="capacidad"),
    path("despachos/", views.despachos, name="despachos"),
    path("alertas/", views.alertas, name="alertas"),
    path("<int:pk>/despachar/", views.despachar, name="despachar"),
]
