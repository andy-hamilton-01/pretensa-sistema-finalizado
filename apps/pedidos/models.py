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
    """Ciclo de estados del Cuadro 5.3 (Capítulo V, apartado 5.2.1.5).

    Confirmado (comercial) → Programado (gerencia) → En producción (pista) →
    En patio (cierre con ensayo de transferencia conforme) → Reservado
    (comercial aparta piezas y ubicación) → Despachado (despacho). La vigueta
    con existencia de todas sus longitudes pasa de Confirmado a Reservado."""

    CONFIRMADO = "confirmado"
    PROGRAMADO = "programado"
    EN_PRODUCCION = "en_produccion"
    EN_PATIO = "en_patio"
    RESERVADO = "reservado"
    DESPACHADO = "despachado"
    ESTADOS = [
        (CONFIRMADO, "Confirmado"),
        (PROGRAMADO, "Programado"),
        (EN_PRODUCCION, "En producción"),
        (EN_PATIO, "En patio"),
        (RESERVADO, "Reservado"),
        (DESPACHADO, "Despachado"),
    ]
    RESPONSABLE = {
        CONFIRMADO: "Área comercial", PROGRAMADO: "Gerencia de Producción y Logística",
        EN_PRODUCCION: "Encargado de pista", EN_PATIO: "Encargado de pista y laboratorio",
        RESERVADO: "Área comercial", DESPACHADO: "Despacho",
    }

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
    reservado_en = models.DateTimeField(null=True, blank=True)
    reservado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")
    ubicacion_reserva = models.CharField("ubicación apartada", max_length=40, blank=True)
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
    def es_premoldeado(self):
        """Un pedido es de premoldeado si alguna de sus líneas no es vigueta."""
        return any(not l.producto.familia.es_vigueta for l in self.lineas.all())

    @property
    def familia_texto(self):
        return "Premoldeado" if self.es_premoldeado else "Vigueta"

    @property
    def corridas(self):
        from apps.produccion.models import Corrida

        return Corrida.objects.filter(piezas__linea_pedido__pedido=self).exclude(estado=Corrida.ANULADA).distinct()

    @property
    def pendiente_transferencia(self):
        """Corridas cerradas del pedido sin ensayo de transferencia conforme."""
        return [c for c in self.corridas.filter(estado="cerrada") if not c.transferencia_conforme]

    @property
    def piezas(self):
        return self.lineas.aggregate(t=Sum("cantidad"))["t"] or 0

    @property
    def metros(self):
        return round(sum(float(l.longitud_m) * l.cantidad for l in self.lineas.all()), 2)

    def actualizar_estado(self, guardar=True, usuario=None):
        """Recalcula el estado del pedido a partir de sus líneas, sus corridas y la reserva."""
        lineas = list(self.lineas.all())
        produccion = [l for l in lineas if not l.atender_de_stock]
        if not lineas:
            nuevo = self.CONFIRMADO
        elif all(l.piezas_despachadas >= l.cantidad for l in lineas):
            nuevo = self.DESPACHADO
        elif self.reservado_en:
            nuevo = self.RESERVADO
        elif not produccion:
            nuevo = self.CONFIRMADO  # todo de stock: se reserva al comprometer
        elif all(l.piezas_producidas >= l.cantidad for l in produccion) and not self.pendiente_transferencia:
            nuevo = self.EN_PATIO
        elif any(l.piezas_en_proceso_o_producidas > 0 for l in produccion):
            nuevo = self.EN_PRODUCCION
        elif any(l.piezas_programadas > 0 for l in produccion):
            nuevo = self.PROGRAMADO
        else:
            nuevo = self.CONFIRMADO
        if nuevo != self.estado:
            self.estado = nuevo
            if guardar and self.pk:
                self.save(update_fields=["estado"])
                HistorialEstado.objects.create(pedido=self, estado=nuevo, usuario=usuario)
        return nuevo


class HistorialEstado(models.Model):
    """Cada cambio de estado del pedido, con su fecha y hora y quien lo produjo."""

    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="historial")
    estado = models.CharField(max_length=15, choices=Pedido.ESTADOS)
    fecha = models.DateTimeField(default=timezone.now)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["fecha", "id"]
        verbose_name = "historial de estado"
        verbose_name_plural = "historial de estados"

    def __str__(self):
        return f"{self.pedido.codigo}: {self.get_estado_display()} ({self.fecha:%d/%m/%Y %H:%M})"

    @property
    def responsable(self):
        return Pedido.RESPONSABLE.get(self.estado, "")


class CambioFecha(models.Model):
    """Registro de cada cambio de la fecha comprometida (apartado 5.2.1.5 c).

    El motivo es de una lista cerrada para que la causa de los atrasos pueda
    analizarse; «Otro» exige describirlo."""

    MP_NO_CUBIERTA = "mp"
    CORRIDA_NO_INICIADA = "corrida"
    ENSAYO_NO_CONFORME = "ensayo"
    PEDIDO_URGENTE = "urgente"
    SOLICITUD_CLIENTE = "cliente"
    FALLA_EQUIPO = "equipo"
    OTRO = "otro"
    MOTIVOS = [
        (MP_NO_CUBIERTA, "Materia prima no cubierta"),
        (CORRIDA_NO_INICIADA, "Corrida no iniciada en la fecha prevista"),
        (ENSAYO_NO_CONFORME, "Ensayo de transferencia no conforme"),
        (PEDIDO_URGENTE, "Se adelantó un pedido urgente"),
        (SOLICITUD_CLIENTE, "Solicitud del cliente"),
        (FALLA_EQUIPO, "Falla de equipo"),
        (OTRO, "Otro (describir)"),
    ]

    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="cambios_fecha")
    fecha_anterior = models.DateField(null=True, blank=True)
    fecha_nueva = models.DateField()
    motivo = models.CharField(max_length=10, choices=MOTIVOS)
    detalle = models.CharField(max_length=200, blank=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    registrado_en = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-registrado_en", "-id"]
        verbose_name = "cambio de fecha comprometida"
        verbose_name_plural = "cambios de fecha comprometida"

    def __str__(self):
        return f"{self.pedido.codigo}: {self.fecha_anterior} → {self.fecha_nueva} ({self.get_motivo_display()})"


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
