from django.apps import AppConfig, apps
from django.db.models.signals import post_delete, post_save

# Modelos cuyos cambios quedan registrados en la auditoría
AUDITADOS = [
    "pedidos.Pedido", "pedidos.Despacho",
    "produccion.ProgramaProduccion", "produccion.Corrida", "produccion.Ensayo",
    "produccion.EventoCambio",
    "inventario.LoteMateriaPrima", "inventario.MovimientoInventario",
    "inventario.OrdenCompra", "inventario.MovimientoProductoTerminado",
    "catalogo.Producto", "catalogo.Parametro", "catalogo.Insumo",
]


def _registrar(sender, instance, accion):
    from .middleware import usuario_actual
    from .models import Auditoria

    usuario = usuario_actual()
    if usuario is not None and not usuario.is_authenticated:
        usuario = None
    if usuario is None:
        return  # cargas masivas (comandos, migraciones) no se auditan
    Auditoria.objects.create(
        usuario=usuario,
        accion=accion,
        modelo=sender._meta.verbose_name,
        objeto_id=str(instance.pk),
        descripcion=str(instance)[:255],
    )


def _al_guardar(sender, instance, created, raw=False, **kwargs):
    if not raw:
        _registrar(sender, instance, "crear" if created else "modificar")


def _al_eliminar(sender, instance, **kwargs):
    _registrar(sender, instance, "eliminar")


class CuentasConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.cuentas"
    verbose_name = "Cuentas y auditoría"

    def ready(self):
        for etiqueta in AUDITADOS:
            modelo = apps.get_model(etiqueta)
            post_save.connect(_al_guardar, sender=modelo, dispatch_uid=f"aud-s-{etiqueta}")
            post_delete.connect(_al_eliminar, sender=modelo, dispatch_uid=f"aud-d-{etiqueta}")
