from django.urls import path

from . import views

app_name = "reportes"
urlpatterns = [
    path("", views.indice, name="indice"),
    path("tablero/", views.tablero, name="tablero"),
    path("tablero/linea-base/", views.linea_base, name="linea_base"),
    path("programa.pdf", views.programa_pdf, name="programa_pdf"),
    path("programa/<int:pk>/pdf/", views.ir_pdf_programa, name="programa_pk_pdf"),
    path("parte-diario/", views.parte_diario, name="parte_diario"),
    path("kardex-materia-prima.xlsx", views.kardex_mp, name="kardex_mp"),
    path("kardex-producto-terminado.xlsx", views.kardex_pt, name="kardex_pt"),
    path("pedidos.pdf", views.pedidos_pdf, name="pedidos_pdf"),
    path("trazabilidad/", views.trazabilidad, name="trazabilidad"),
]
