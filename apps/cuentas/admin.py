from django.contrib import admin

from .models import Auditoria


@admin.register(Auditoria)
class AuditoriaAdmin(admin.ModelAdmin):
    list_display = ("fecha", "usuario", "accion", "modelo", "objeto_id", "descripcion")
    list_filter = ("accion", "modelo")
    search_fields = ("descripcion", "objeto_id")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


admin.site.site_header = "PRETENSA — Administración de catálogos"
admin.site.site_title = "PRETENSA"
admin.site.index_title = "Usuarios, roles y catálogos"
