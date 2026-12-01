"""
Producción: programas, corridas (una por pista y día), patrón de corte con
sus piezas, cambios de máquina o de molde y ensayos de resistencia.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum

from apps.catalogo.models import Maquina, Molde, Pista, Producto, param


class ProgramaProduccion(models.Model):
    BORRADOR = "borrador"
    APROBADO = "aprobado"
    ESTADOS = [(BORRADOR, "Borrador"), (APROBADO, "Aprobado")]
    REGLAS = [("edd", "EDD (fecha comprometida)"), ("agrupado", "EDD con agrupamiento por familia y molde"),
              ("quincenal", "Regla quincenal: grupos por máquina y molde (Capítulo V)")]

    nombre = models.CharField(max_length=80)
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField(null=True, blank=True)
    regla = models.CharField(max_length=10, choices=REGLAS, default="quincenal")
    estado = models.CharField(max_length=10, choices=ESTADOS, default=BORRADOR)
    resumen = models.JSONField(default=dict, blank=True, help_text="Comparación de reglas al generar el programa.")
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    creado_en = models.DateTimeField(auto_now_add=True)
    aprobado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    aprobado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-fecha_inicio", "-id"]
        verbose_name = "programa de producción"
        verbose_name_plural = "programas de producción"

    def __str__(self):
        return self.nombre


class Corrida(models.Model):
    """Una corrida = una pista vaciada en un día con un producto.

    En una pista combinada (dos espesores de losa en la misma corrida) hay dos
    registros con el mismo ``grupo_combinado``; así se reproduce el registro
    de 2025 (468 registros = 455 corridas).
    """

    PROGRAMADA = "programada"
    EN_PROCESO = "en_proceso"
    CERRADA = "cerrada"
    ANULADA = "anulada"
    ESTADOS = [(PROGRAMADA, "Programada"), (EN_PROCESO, "En proceso"), (CERRADA, "Cerrada"), (ANULADA, "Anulada")]

    codigo = models.CharField(max_length=20, db_index=True)
    programa = models.ForeignKey(ProgramaProduccion, null=True, blank=True, on_delete=models.SET_NULL, related_name="corridas")
    fecha = models.DateField(db_index=True)
    orden = models.PositiveIntegerField(default=0, help_text="Orden dentro del día (desempate cronológico).")
    pista = models.ForeignKey(Pista, on_delete=models.PROTECT, related_name="corridas")
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="corridas")
    maquina = models.ForeignKey(Maquina, on_delete=models.PROTECT)
    molde = models.ForeignKey(Molde, null=True, blank=True, on_delete=models.PROTECT)
    hileras = models.PositiveSmallIntegerField()
    longitud_pista_m = models.DecimalField(max_digits=6, decimal_places=2)
    grupo_combinado = models.CharField(max_length=20, blank=True, db_index=True)
    estado = models.CharField(max_length=12, choices=ESTADOS, default=PROGRAMADA, db_index=True)
    # Resultados (se llenan al cerrar la corrida)
    remanente_por_hilera_m = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    remanente_total_m = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0"))
    ml_efectivos = models.DecimalField("ml efectivos", max_digits=10, decimal_places=2, default=Decimal("0"))
    ml_observados = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0"))
    remanente_esperado_m = models.DecimalField(
        "remanente esperado por hilera (m)", max_digits=6, decimal_places=2, null=True, blank=True,
        help_text="Lo que propuso el optimizador de corte.",
    )
    inicio_vaciado = models.DateTimeField(null=True, blank=True)
    fin_vaciado = models.DateTimeField(null=True, blank=True)
    origen = models.CharField(max_length=20, default="sistema")
    cerrada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    cerrada_en = models.DateTimeField(null=True, blank=True)
    observacion = models.CharField("observación", max_length=200, blank=True)

    class Meta:
        ordering = ["-fecha", "pista__numero", "orden"]

    def __str__(self):
        return f"{self.codigo} · {self.pista} · {self.producto.codigo} · {self.fecha:%d/%m/%Y}"

    @property
    def combinada(self):
        return bool(self.grupo_combinado)

    @property
    def minimo_tecnico_m(self):
        return self.producto.familia.minimo_tecnico_m

    @property
    def remanente_evitable_m(self):
        """Lo que excede el mínimo técnico de la familia (por hilera × hileras)."""
        if self.remanente_por_hilera_m is None or not self.remanente_total_m:
            return Decimal("0")  # p. ej. la mitad de una pista combinada que no registra remanente
        exceso = self.remanente_por_hilera_m - self.minimo_tecnico_m
        return max(Decimal("0"), exceso) * self.hileras

    @property
    def ml_vaciados(self):
        """Metros de hilera vaciados: piezas + remanente + observado."""
        return self.ml_efectivos + self.remanente_total_m + self.ml_observados

    @property
    def piezas_plan(self):
        return self.piezas.aggregate(t=Sum("cantidad_plan"))["t"] or 0

    @property
    def piezas_real(self):
        return self.piezas.aggregate(t=Sum("cantidad_real"))["t"] or 0

    @property
    def pedidos(self):
        from apps.pedidos.models import Pedido

        return Pedido.objects.filter(lineas__piezas_corrida__corrida=self).distinct()


    @property
    def ensayo_transferencia(self):
        """Último ensayo de 24 h: el que decide si se puede destensar."""
        return self.ensayos.filter(edad="24h").order_by("-fecha", "-id").first()

    @property
    def transferencia_conforme(self):
        e = self.ensayo_transferencia
        return bool(e and e.conforme)


class PiezaCorrida(models.Model):
    """Una fila del patrón de corte: longitud × piezas por hilera, para un pedido o para stock."""

    UBICACIONES = [(f"F{i}", f"Fila F{i}") for i in range(1, 7)]

    corrida = models.ForeignKey(Corrida, on_delete=models.CASCADE, related_name="piezas")
    longitud_m = models.DecimalField(max_digits=5, decimal_places=2)
    piezas_por_hilera = models.PositiveIntegerField(default=0)
    cantidad_plan = models.PositiveIntegerField(default=0)
    cantidad_real = models.PositiveIntegerField(null=True, blank=True)
    linea_pedido = models.ForeignKey(
        "pedidos.LineaPedido", null=True, blank=True, on_delete=models.SET_NULL, related_name="piezas_corrida"
    )
    es_relleno = models.BooleanField(default=False, help_text="Pieza de relleno destinada a stock.")
    ajuste_regla = models.IntegerField(
        default=0, help_text="Piezas que la regla de combinación sumó (+) o restó (−) a esta longitud (tope anual del 5 %).")
    ubicacion = models.CharField(max_length=3, choices=UBICACIONES, blank=True)

    class Meta:
        ordering = ["corrida", "-longitud_m"]

    def __str__(self):
        destino = self.linea_pedido.pedido.codigo if self.linea_pedido_id else "stock"
        return f"{self.longitud_m} m × {self.cantidad_plan} ({destino})"


class ExcepcionSecuencia(models.Model):
    """Paso 5 de la regla quincenal: un pedido que no admite espera se adelanta y se registra el motivo."""

    programa = models.ForeignKey(ProgramaProduccion, on_delete=models.CASCADE, related_name="excepciones")
    corrida = models.ForeignKey("Corrida", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    pedidos = models.CharField(max_length=120, blank=True)
    motivo = models.CharField(max_length=250)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    registrado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["registrado_en", "id"]
        verbose_name = "excepción de la secuencia"
        verbose_name_plural = "excepciones de la secuencia"

    def __str__(self):
        return f"{self.programa}: {self.motivo}"


class EventoCambio(models.Model):
    """Registro del cambio de máquina o de molde con el método estandarizado (apartado 5.2.1.2 b)."""

    MAQUINA = "maquina"
    MOLDE = "molde"
    TIPOS = [(MAQUINA, "Cambio de máquina"), (MOLDE, "Cambio de molde")]
    E_A_V = "e_v"
    V_A_E = "v_e"
    DE_MOLDE = "molde"
    TIPOS_CAMBIO = [(E_A_V, "Extrusora → viguetera"), (V_A_E, "Viguetera → extrusora"), (DE_MOLDE, "Cambio de molde")]
    META_MIN = {E_A_V: 26.2, V_A_E: 33.0, DE_MOLDE: 17.0}  # duración propuesta, Tabla 5.6

    pista = models.ForeignKey(Pista, on_delete=models.PROTECT)
    tipo = models.CharField(max_length=10, choices=TIPOS)
    sentido = models.CharField(max_length=40, blank=True, help_text="p. ej. viguetera → extrusora, LH 16 → LH 10")
    tipo_cambio = models.CharField("tipo de cambio", max_length=6, choices=TIPOS_CAMBIO, blank=True)
    pista_limpia = models.BooleanField("pista limpia y lavada", default=False)
    molde_correcto = models.BooleanField("molde correcto verificado", default=False)
    ganchos_colocados = models.BooleanField("ganchos colocados", default=False)
    cargador_reservado = models.BooleanField("cargador reservado el día anterior", default=False)
    corrida = models.ForeignKey(Corrida, null=True, blank=True, on_delete=models.SET_NULL, related_name="cambios")
    inicio = models.DateTimeField()
    fin = models.DateTimeField()
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    observacion = models.CharField("observación", max_length=200, blank=True)

    class Meta:
        ordering = ["-inicio"]
        verbose_name = "evento de cambio"
        verbose_name_plural = "eventos de cambio"

    def __str__(self):
        return f"{self.get_tipo_display()} {self.pista} {self.inicio:%d/%m/%Y %H:%M}"

    @property
    def checklist_completa(self):
        return self.pista_limpia and self.molde_correcto and self.ganchos_colocados

    @property
    def duracion_min(self):
        return round((self.fin - self.inicio).total_seconds() / 60, 1)

    @property
    def duracion_h(self):
        return round((self.fin - self.inicio).total_seconds() / 3600, 2)


class Ensayo(models.Model):
    EDADES = [("24h", "24 horas"), ("7d", "7 días"), ("28d", "28 días")]

    corrida = models.ForeignKey(Corrida, on_delete=models.CASCADE, related_name="ensayos")
    edad = models.CharField(max_length=3, choices=EDADES)
    fecha = models.DateField()
    resistencia_mpa = models.DecimalField("resistencia (MPa)", max_digits=5, decimal_places=2)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-fecha"]

    def __str__(self):
        return f"Ensayo {self.get_edad_display()} de {self.corrida.codigo}: {self.resistencia_mpa} MPa"

    @property
    def minimo_norma(self):
        """Mínimo de la norma. A 24 h es la resistencia para destensar (ensayo de transferencia):
        la de la vigueta para las viguetas y un parámetro editable para los premoldeados."""
        if self.edad == "24h":
            return param("norma-vp-24h-mpa") if self.corrida.producto.familia.es_vigueta \
                else param("transferencia-premoldeado-mpa")
        if not self.corrida.producto.familia.es_vigueta:
            return None
        if self.edad == "28d":
            return param("norma-vp-28d-mpa")
        return None

    @property
    def conforme(self):
        minimo = self.minimo_norma
        return None if minimo is None else self.resistencia_mpa >= minimo


class VentaMensual(models.Model):
    """Venta mensual de vigueta en metros lineales: base del pronóstico (Tabla 3.9 y 5.2)."""

    REGISTRO_2025 = "registro_2025"
    SISTEMA = "sistema"
    MANUAL = "manual"
    ORIGENES = [(REGISTRO_2025, "Registro de ventas 2025"), (SISTEMA, "Despachos del sistema"), (MANUAL, "Registro manual")]

    anio = models.PositiveSmallIntegerField("año")
    mes = models.PositiveSmallIntegerField()
    ml = models.DecimalField("metros lineales", max_digits=12, decimal_places=2)
    origen = models.CharField(max_length=15, choices=ORIGENES, default=MANUAL)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    registrado_en = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("anio", "mes")
        ordering = ["anio", "mes"]
        verbose_name = "venta mensual de vigueta"
        verbose_name_plural = "ventas mensuales de vigueta"

    def __str__(self):
        return f"{self.mes:02d}/{self.anio}: {self.ml} ml"

    def clean(self):
        from django.core.exceptions import ValidationError

        if not 1 <= (self.mes or 0) <= 12:
            raise ValidationError("El mes debe estar entre 1 y 12.")
        if self.ml is not None and self.ml < 0:
            raise ValidationError("La venta no puede ser negativa.")


class MuestreoCuadrilla(models.Model):
    """Ocupación de la cuadrilla en el cambio, por muestreo trimestral (indicador 5 del tablero, captura manual)."""

    fecha = models.DateField()
    minutos_operacion = models.DecimalField("minutos-hombre en operación y transporte", max_digits=7, decimal_places=1)
    minutos_totales = models.DecimalField("minutos-hombre totales", max_digits=7, decimal_places=1)
    observacion = models.CharField("observación", max_length=200, blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = "muestreo de la cuadrilla"
        verbose_name_plural = "muestreos de la cuadrilla"

    def __str__(self):
        return f"Muestreo {self.fecha:%d/%m/%Y}: {self.ocupacion:.1f} %"

    @property
    def ocupacion(self):
        return float(100 * self.minutos_operacion / self.minutos_totales) if self.minutos_totales else 0.0

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.minutos_totales is not None and self.minutos_totales <= 0:
            raise ValidationError("Los minutos-hombre totales deben ser mayores que cero.")
        if None not in (self.minutos_operacion, self.minutos_totales) and not 0 <= self.minutos_operacion <= self.minutos_totales:
            raise ValidationError("Los minutos en operación deben estar entre cero y los totales.")
