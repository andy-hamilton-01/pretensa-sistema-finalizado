from django.urls import path

from . import views

app_name = "produccion"
urlpatterns = [
    path("programas/", views.programas, name="programas"),
    path("programas/propuesta/", views.propuesta, name="propuesta"),
    path("programas/<int:pk>/", views.programa, name="programa"),
    path("programa-del-dia/", views.programa_dia, name="programa_dia"),
    path("corridas/", views.corridas, name="corridas"),
    path("corridas/<int:pk>/", views.corrida, name="corrida"),
    path("corridas/<int:pk>/cerrar/", views.cerrar, name="cerrar"),
    path("corte/", views.corte_view, name="corte"),
    path("regla-de-combinacion/", views.regla, name="regla"),
    path("cambios/", views.cambios, name="cambios"),
    path("ensayos/", views.ensayos, name="ensayos"),
    path("plan-maestro/", views.maestro, name="maestro"),
]
