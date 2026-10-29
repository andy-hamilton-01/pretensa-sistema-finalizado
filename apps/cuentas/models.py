from django.conf import settings
from django.db import models


class Auditoria(models.Model):
    """Registro de quién hizo qué y cuándo sobre los registros principales."""

    ACCIONES = [("crear", "Creación"), ("modificar", "Modificación"), ("eliminar", "Eliminación")]

    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    accion = models.CharField(max_length=10, choices=ACCIONES)
    modelo = models.CharField(max_length=60)
    objeto_id = models.CharField(max_length=40)
    descripcion = models.CharField(max_length=255)

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "registro de auditoría"
        verbose_name_plural = "auditoría"

    def __str__(self):
        return f"{self.fecha:%d/%m/%Y %H:%M} {self.usuario} {self.accion} {self.modelo} {self.objeto_id}"
