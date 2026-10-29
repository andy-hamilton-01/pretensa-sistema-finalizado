from django.urls import path

from . import views

app_name = "catalogo"
urlpatterns = [path("parametros/", views.parametros, name="parametros")]
