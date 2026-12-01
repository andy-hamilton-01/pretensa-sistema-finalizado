"""
Inventarios: lotes y movimientos de materia prima, órdenes de compra y
existencias de producto terminado por producto × longitud × ubicación.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.catalogo.models import Insumo, Producto, Proveedor


class OrdenCompra(models.Model):
    PENDIENTE = "pendiente"
    RECIBIDA = "recibida"
    ESTADOS = [(PENDIENTE, "Pendiente"), (RECIBIDA, "Recibida")]

    codigo = models.CharField("código", max_length=20, unique=True)
    insumo = models.ForeignKey(Insumo, on_delete=models.PROTECT, related_name="ordenes")
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT)
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    fecha_pedido = models.DateField(default=timezone.localdate)
    fecha_esperada = models.DateField(
        "entrega esperada", null=True, blank=True,
        help_text="Vacío: fecha del pedido más el plazo medio de reposición del insumo.")
    fecha_recepcion = models.DateField("fecha de recepción", null=True, blank=True)
    estado = models.CharField(max_length=10, choices=ESTADOS, default=PENDIENTE)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-fecha_pedido", "-id"]
        verbose_name = "orden de compra"
        verbose_name_plural = "órdenes de compra"

    def __str__(self):
        return f"{self.codigo} · {self.insumo.nombre}"

    @property
    def entrega_esperada(self):
        if self.fecha_esperada:
            return self.fecha_esperada
        import math

        from apps.catalogo.calendario import sumar_habiles
        from apps.inventario.servicios import plazo_tres_puntos

        media, _, _ = plazo_tres_puntos(self.insumo)
        return sumar_habiles(self.fecha_pedido, math.ceil(media))

    @property
    def plazo_dias(self):
        """Plazo de reposición real: el dato que hoy no existe en la empresa."""
        if self.fecha_recepcion:
            return (self.fecha_recepcion - self.fecha_pedido).days
        return None


class LoteMateriaPrima(models.Model):
    codigo = models.CharField(max_length=30, unique=True)
    insumo = models.ForeignKey(Insumo, on_delete=models.PROTECT, related_name="lotes")
    proveedor = models.ForeignKey(Proveedor, null=True, blank=True, on_delete=models.PROTECT)
    orden_compra = models.ForeignKey(OrdenCompra, null=True, blank=True, on_delete=models.SET_NULL, related_name="lotes")
    guia = models.CharField("guía de remisión", max_length=40, blank=True)
    fecha_ingreso = models.DateField(default=timezone.localdate)
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    saldo = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["fecha_ingreso", "id"]  # FIFO
        verbose_name = "lote de materia prima"
        verbose_name_plural = "lotes de materia prima"

    def __str__(self):
        return f"{self.codigo} ({self.insumo.nombre})"


class MovimientoInventario(models.Model):
    INGRESO = "ingreso"
    CONSUMO = "consumo"
    AJUSTE = "ajuste"
    TIPOS = [(INGRESO, "Ingreso"), (CONSUMO, "Consumo por corrida"), (AJUSTE, "Ajuste por conteo")]

    fecha = models.DateTimeField(default=timezone.now, db_index=True)
    insumo = models.ForeignKey(Insumo, on_delete=models.PROTECT, related_name="movimientos")
    lote = models.ForeignKey(LoteMateriaPrima, null=True, blank=True, on_delete=models.PROTECT, related_name="movimientos")
    tipo = models.CharField(max_length=10, choices=TIPOS)
    cantidad = models.DecimalField(max_digits=12, decimal_places=3, help_text="Positivo entra, negativo sale.")
    saldo_resultante = models.DecimalField(max_digits=14, decimal_places=3)
    corrida = models.ForeignKey("produccion.Corrida", null=True, blank=True, on_delete=models.PROTECT, related_name="consumos")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    observacion = models.CharField("observación", max_length=200, blank=True)

    class Meta:
        ordering = ["fecha", "id"]
        verbose_name = "movimiento de materia prima"
        verbose_name_plural = "movimientos de materia prima"

    def __str__(self):
        return f"{self.get_tipo_display()} {self.cantidad} {self.insumo.unidad} de {self.insumo.nombre}"


class ExistenciaProductoTerminado(models.Model):
    UBICACIONES = [(f"F{i}", f"Fila F{i}") for i in range(1, 7)]

    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="existencias")
    longitud_m = models.DecimalField(max_digits=5, decimal_places=2)
    ubicacion = models.CharField(max_length=3, choices=UBICACIONES)
    cantidad = models.IntegerField(default=0)

    class Meta:
        unique_together = ("producto", "longitud_m", "ubicacion")
        ordering = ["ubicacion", "producto__codigo", "-longitud_m"]
        verbose_name = "existencia de producto terminado"
        verbose_name_plural = "existencias de producto terminado"

    def __str__(self):
        return f"{self.producto.codigo} {self.longitud_m} m en {self.ubicacion}: {self.cantidad}"


class MovimientoProductoTerminado(models.Model):
    ENTRADA = "entrada"
    SALIDA = "salida"
    AJUSTE = "ajuste"
    TIPOS = [(ENTRADA, "Entrada desde corrida"), (SALIDA, "Salida por despacho"), (AJUSTE, "Ajuste por conteo")]

    fecha = models.DateTimeField(default=timezone.now, db_index=True)
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT)
    longitud_m = models.DecimalField(max_digits=5, decimal_places=2)
    ubicacion = models.CharField(max_length=3)
    tipo = models.CharField(max_length=10, choices=TIPOS)
    cantidad = models.IntegerField(help_text="Positivo entra, negativo sale.")
    saldo_resultante = models.IntegerField(default=0)
    corrida = models.ForeignKey("produccion.Corrida", null=True, blank=True, on_delete=models.PROTECT)
    despacho = models.ForeignKey("pedidos.Despacho", null=True, blank=True, on_delete=models.PROTECT)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    observacion = models.CharField("observación", max_length=200, blank=True)

    class Meta:
        ordering = ["fecha", "id"]
        verbose_name = "movimiento de producto terminado"
        verbose_name_plural = "movimientos de producto terminado"

    def __str__(self):
        return f"{self.get_tipo_display()} {self.cantidad} × {self.producto.codigo} {self.longitud_m} m ({self.ubicacion})"


def saldo_insumo(insumo):
    from django.db.models import Sum

    return insumo.lotes.aggregate(t=Sum("saldo"))["t"] or Decimal("0")
