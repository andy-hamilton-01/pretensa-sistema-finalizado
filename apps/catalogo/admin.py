from django.contrib import admin

from .models import Dosificacion, Familia, Insumo, Maquina, Molde, Parametro, Pista, Producto, Proveedor


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ("codigo", "familia", "molde", "longitud_min_m", "longitud_max_m", "precio_bs_ml", "hileras", "curado_h", "activo")
    list_filter = ("familia", "activo")
    search_fields = ("codigo", "nombre")


class DosificacionInline(admin.TabularInline):
    model = Dosificacion
    extra = 0


@admin.register(Familia)
class FamiliaAdmin(admin.ModelAdmin):
    list_display = ("codigo", "nombre", "maquina", "minimo_tecnico_m", "pistas_preferidas")
    inlines = [DosificacionInline]


@admin.register(Pista)
class PistaAdmin(admin.ModelAdmin):
    list_display = ("numero", "longitud_m", "observacion")
    filter_horizontal = ("familias",)


@admin.register(Insumo)
class InsumoAdmin(admin.ModelAdmin):
    list_display = ("codigo", "nombre", "unidad", "precio_unitario", "consumo_anual_estimado", "plazo_reposicion_dias", "clase_abc")


@admin.register(Proveedor)
class ProveedorAdmin(admin.ModelAdmin):
    list_display = ("codigo", "nombre", "rubro", "calificacion", "entrega_a_tiempo")
    list_filter = ("rubro",)


@admin.register(Parametro)
class ParametroAdmin(admin.ModelAdmin):
    list_display = ("clave", "valor", "unidad", "descripcion", "fuente")
    list_editable = ("valor",)


admin.site.register(Maquina)
admin.site.register(Molde)
