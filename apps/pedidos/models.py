"""
Seguimiento de pedidos: desde la confirmación en Odoo (código SO) hasta el
despacho. La cotización, la venta y la facturación siguen en Odoo.
"""
from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from apps.catalogo.models import Producto


class Cliente(models.Model):
    """Solo se guarda un código: no se registran nombres de clientes."""

    codigo = models.CharField(max_length=20, unique=True)
    segmento = models.CharField(max_length=40, blank=True, help_text="Constructora, particular, distribuidor…")

    class Meta:
        ordering = ["codigo"]

    def __str__(self):
        return self.codigo


class Pedido(models.Model):
    CONFIRMADO = "confirmado"
    PROGRAMADO = "programado"
    EN_PRODUCCION = "en_produccion"
    PRODUCIDO = "producido"
    DESPACHADO = "despachado"
    ESTADOS = [
        (CONFIRMADO, "Confirmado"),
        (PROGRAMADO, "Programado"),
        (EN_PRODUCCION, "En producción"),
        (PRODUCIDO, "Producido"),
        (DESPACHADO, "Despachado"),
    ]

    codigo = models.CharField(
        "código SO", max_length=20, unique=True,
        validators=[RegexValidator(r"^SO\d{3,}$", "El código debe tener el formato de Odoo, p. ej. SO131841.")],
    )
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="pedidos")
    fecha_confirmacion = models.DateField("fecha de confirmación", default=timezone.localdate)
    fecha_solicitada = models.DateField(help_text="Fecha que pide el cliente.")
    fecha_comprometida = models.DateField(
        null=True, blank=True, help_text="Fecha que la empresa promete tras verificar capacidad y existencias."
    )
    estado = models.CharField(max_length=15, choices=ESTADOS, default=CONFIRMADO, db_index=True)
    observacion = models.CharField("observación", max_length=200, blank=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha_confirmacion", "-codigo"]

    def __str__(self):
        return self.codigo

    # ---- fechas e indicadores -------------------------------------------
    @property
    def fecha_despacho_real(self):
        """Fecha del último despacho, solo cuando el pedido está completo."""
        if self.estado != self.DESPACHADO:
            return None
        ultimo = self.despachos.order_by("-fecha").first()
        return ultimo.fecha if ultimo else None

    def dias_atraso(self, hoy=None):
        if not self.fecha_comprometida:
            return 0
        referencia = self.fecha_despacho_real or (hoy or timezone.localdate())
        if self.estado != self.DESPACHADO and referencia <= self.fecha_comprometida:
            return 0
        return max(0, (referencia - self.fecha_comprometida).days)

    @property
    def atrasado(self):
        """Bandera calculada: despachado después de lo comprometido, o vencido sin despachar."""
        return self.dias_atraso() > 0

    @property
    def cumplio_solicitada(self):
        real = self.fecha_despacho_real
        return None if real is None else real <= self.fecha_solicitada

    @property
    def cumplio_comprometida(self):
        real = self.fecha_despacho_real
        if real is None or not self.fecha_comprometida:
            return None
        return real <= self.fecha_comprometida

    @property
    def piezas(self):
        return self.lineas.aggregate(t=Sum("cantidad"))["t"] or 0

    @property
    def metros(self):
        return round(sum(float(l.longitud_m) * l.cantidad for l in self.lineas.all()), 2)

    def actualizar_estado(self, guardar=True):
        """Recalcula el estado del pedido a partir de sus líneas."""
        lineas = list(self.lineas.all())
        if not lineas:
            nuevo = self.CONFIRMADO
        elif all(l.piezas_despachadas >= l.cantidad for l in lineas):
            nuevo = self.DESPACHADO
        elif all(l.atender_de_stock or l.piezas_producidas >= l.cantidad for l in lineas):
            nuevo = self.PRODUCIDO
        elif any(l.piezas_en_proceso_o_producidas > 0 for l in lineas):
            nuevo = self.EN_PRODUCCION
        elif any(l.piezas_programadas > 0 for l in lineas):
            nuevo = self.PROGRAMADO
        else:
            nuevo = self.CONFIRMADO
        if nuevo != self.estado:
            self.estado = nuevo
            if guardar:
                self.save(update_fields=["estado"])
        return nuevo


class LineaPedido(models.Model):
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="lineas")
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT)
    longitud_m = models.DecimalField("longitud (m)", max_digits=5, decimal_places=2)
    cantidad = models.PositiveIntegerField("piezas")
    atender_de_stock = models.BooleanField(
        default=False, help_text="La promesa de entrega encontró saldo de producto terminado suficiente."
    )

    class Meta:
        ordering = ["producto__codigo", "-longitud_m"]

    def __str__(self):
        return f"{self.pedido.codigo}: {self.cantidad} × {self.producto.codigo} {self.longitud_m} m"

    def _piezas(self, estados, campo="cantidad_plan"):
        from apps.produccion.models import PiezaCorrida

        qs = PiezaCorrida.objects.filter(linea_pedido=self, corrida__estado__in=estados)
        return qs.aggregate(t=Sum(campo))["t"] or 0

    @property
    def piezas_programadas(self):
        from apps.produccion.models import Corrida

        return self._piezas([Corrida.PROGRAMADA, Corrida.EN_PROCESO, Corrida.CERRADA])

    @property
    def piezas_en_proceso_o_producidas(self):
        from apps.produccion.models import Corrida

        return self._piezas([Corrida.EN_PROCESO, Corrida.CERRADA])

    @property
    def piezas_producidas(self):
        from apps.produccion.models import Corrida

        return self._piezas([Corrida.CERRADA], "cantidad_real")

    @property
    def piezas_despachadas(self):
        return self.despachado.aggregate(t=Sum("cantidad"))["t"] or 0

    @property
    def pendiente_programar(self):
        if self.atender_de_stock:
            return 0
        return max(0, self.cantidad - self.piezas_programadas)

    @property
    def pendiente_despachar(self):
        return max(0, self.cantidad - self.piezas_despachadas)


class Despacho(models.Model):
    pedido = models.ForeignKey(Pedido, on_delete=models.PROTECT, related_name="despachos")
    fecha = models.DateField(default=timezone.localdate)
    guia = models.CharField("nota de despacho / placa", max_length=40, blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    registrado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha", "-id"]

    def __str__(self):
        return f"Despacho {self.pk} de {self.pedido.codigo} ({self.fecha:%d/%m/%Y})"


class DespachoLinea(models.Model):
    despacho = models.ForeignKey(Despacho, on_delete=models.CASCADE, related_name="lineas")
    linea = models.ForeignKey(LineaPedido, on_delete=models.PROTECT, related_name="despachado")
    cantidad = models.PositiveIntegerField()

    def __str__(self):
        return f"{self.cantidad} × {self.linea.producto.codigo} {self.linea.longitud_m} m"
