"""
Catálogos del sistema: familias, máquinas, moldes, pistas, productos,
insumos, proveedores, dosificaciones y parámetros editables.
"""
from decimal import Decimal

from django.db import models


class Maquina(models.Model):
    VIGUETERA = "viguetera"
    EXTRUSORA = "extrusora"
    TIPOS = [(VIGUETERA, "Viguetera"), (EXTRUSORA, "Extrusora")]

    codigo = models.CharField(max_length=10, unique=True)
    nombre = models.CharField(max_length=80)
    tipo = models.CharField(max_length=10, choices=TIPOS)
    marca = models.CharField(max_length=60, blank=True)
    anio = models.PositiveIntegerField(null=True, blank=True)
    corridas_max_dia = models.PositiveSmallIntegerField(
        default=2,
        help_text="Corridas que la máquina puede vaciar en un día (máximo observado en 2025).",
    )

    class Meta:
        verbose_name = "máquina moldeadora"
        verbose_name_plural = "máquinas moldeadoras"

    def __str__(self):
        return self.nombre


class Familia(models.Model):
    codigo = models.CharField(max_length=5, unique=True)  # VP, LH, PM, LAM, COR
    nombre = models.CharField(max_length=60)
    es_vigueta = models.BooleanField(default=False)
    maquina = models.ForeignKey(Maquina, on_delete=models.PROTECT, related_name="familias")
    minimo_tecnico_m = models.DecimalField(
        "mínimo técnico por hilera (m)", max_digits=5, decimal_places=2,
        help_text="Percentil 5 del remanente por hilera en 2025. Lo que excede se considera evitable.",
    )
    pistas_preferidas = models.CharField(
        max_length=40, blank=True,
        help_text="Números de pista en orden de preferencia, separados por coma (ej. 7,1,2,3).",
    )

    class Meta:
        ordering = ["codigo"]

    def __str__(self):
        return f"{self.codigo} — {self.nombre}"


class Molde(models.Model):
    """Cada espesor de losa hueca es un molde distinto de la extrusora."""

    codigo = models.CharField(max_length=20, unique=True)
    maquina = models.ForeignKey(Maquina, on_delete=models.PROTECT, related_name="moldes")
    descripcion = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return self.codigo


class Pista(models.Model):
    numero = models.PositiveSmallIntegerField(unique=True)
    longitud_m = models.DecimalField(max_digits=6, decimal_places=2)
    familias = models.ManyToManyField(Familia, related_name="pistas")
    observacion = models.CharField("observación", max_length=120, blank=True)

    class Meta:
        ordering = ["numero"]

    def __str__(self):
        return f"Pista {self.numero}"


class Producto(models.Model):
    codigo = models.CharField(max_length=20, unique=True)
    nombre = models.CharField(max_length=80)
    familia = models.ForeignKey(Familia, on_delete=models.PROTECT, related_name="productos")
    molde = models.ForeignKey(Molde, on_delete=models.PROTECT, null=True, blank=True)
    longitud_min_m = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    longitud_max_m = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    peso_kg_ml = models.DecimalField(max_digits=7, decimal_places=2)
    precio_bs_ml = models.DecimalField("precio (Bs/ml)", max_digits=8, decimal_places=2)
    hileras = models.PositiveSmallIntegerField()
    curado_h = models.PositiveSmallIntegerField(default=8)
    m3_por_ml = models.DecimalField(
        "hormigón (m³/ml)", max_digits=8, decimal_places=5,
        help_text="Vigueta: 0,007. Premoldeados: m³ por corrida ÷ (hileras × 165 m).",
    )
    acero_kg_ml = models.DecimalField(
        "acero (kg/ml)", max_digits=6, decimal_places=3, default=Decimal("0"),
        help_text="Solo se conoce el de la vigueta (0,578). Dato pendiente para premoldeados.",
    )
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["familia__codigo", "codigo"]

    def __str__(self):
        return self.codigo

    @property
    def maquina(self):
        return self.familia.maquina

    @property
    def clave_molde(self):
        """Clave usada para contar cambios de molde (la viguetera no cambia de molde)."""
        return self.molde.codigo if self.molde else self.familia.codigo

    def admite_longitud(self, longitud):
        if self.longitud_min_m is not None and longitud < self.longitud_min_m:
            return False
        if self.longitud_max_m is not None and longitud > self.longitud_max_m:
            return False
        return True


class CapacidadPlanta(models.Model):
    """Capacidad de vaciado vigente (Capítulo V, 5.2.1.1): es un parámetro, no una constante.

    La empresa declara una corrida por día y está por confirmar si es de toda la planta o de
    cada máquina; por eso el límite de planta es opcional y tiene vigencia."""

    corridas_dia_planta = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Corridas por día de toda la planta. Vacío: sin límite de planta.")
    corridas_dia_viguetera = models.PositiveSmallIntegerField(default=3)
    corridas_dia_extrusora = models.PositiveSmallIntegerField(default=2)
    vigente_desde = models.DateField()
    vigente_hasta = models.DateField(null=True, blank=True)
    observacion = models.CharField("observación", max_length=200, blank=True)

    class Meta:
        ordering = ["-vigente_desde"]
        verbose_name = "capacidad de la planta"
        verbose_name_plural = "capacidades de la planta"

    def __str__(self):
        planta = self.corridas_dia_planta or "sin límite"
        return f"Desde {self.vigente_desde:%d/%m/%Y}: planta {planta}, viguetera {self.corridas_dia_viguetera}, " \
               f"extrusora {self.corridas_dia_extrusora} corridas/día"

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.vigente_hasta and self.vigente_hasta < self.vigente_desde:
            raise ValidationError("La vigencia termina antes de empezar.")
        if not self.corridas_dia_viguetera and not self.corridas_dia_extrusora:
            raise ValidationError("Al menos una máquina debe tener capacidad.")

    @classmethod
    def vigente(cls, fecha):
        from django.db.models import Q

        return cls.objects.filter(vigente_desde__lte=fecha).filter(
            Q(vigente_hasta__isnull=True) | Q(vigente_hasta__gte=fecha)).order_by("-vigente_desde").first()

    def por_maquina(self):
        return {Maquina.VIGUETERA: self.corridas_dia_viguetera, Maquina.EXTRUSORA: self.corridas_dia_extrusora}


class Insumo(models.Model):
    codigo = models.CharField(max_length=10, unique=True)
    nombre = models.CharField(max_length=60)
    unidad = models.CharField(max_length=10)
    precio_unitario = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Bs por unidad. Vacío si la empresa no lo proporcionó (aditivo).",
    )
    consumo_anual_estimado = models.DecimalField(
        max_digits=14, decimal_places=2, default=0,
        help_text="Consumo de 2025 estimado (Tabla 4.5). Se usa para el ABC mientras no haya movimientos.",
    )
    plazo_reposicion_dias = models.DecimalField(
        max_digits=6, decimal_places=1, default=Decimal("7"),
        help_text="Plazo supuesto hasta que existan órdenes de compra con fecha de pedido y recepción.",
    )
    clase_abc = models.CharField(max_length=1, blank=True)
    # Plazo de reposición por tres puntos (Capítulo V, 5.2.1.4 b): se usa mientras haya
    # menos órdenes recibidas que el parámetro «ordenes-minimas-plazo».
    plazo_min_d = models.DecimalField("plazo mínimo (días hábiles)", max_digits=5, decimal_places=1, default=Decimal("1"))
    plazo_probable_d = models.DecimalField("plazo más probable (días hábiles)", max_digits=5, decimal_places=1, default=Decimal("1"))
    plazo_max_d = models.DecimalField("plazo máximo (días hábiles)", max_digits=5, decimal_places=1, default=Decimal("5"))
    lote_adoptado = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        help_text="Lote que fija la gerencia. Vacío: se sugiere el lote económico (o el que cabe en el almacén).")
    capacidad_almacen = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        help_text="Existencia máxima que cabe en el almacén (cemento: unos 40.000 kg).")
    umbral_gerencia = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        help_text="Umbral de reposición que usa hoy la gerencia (clases B y C, y referencia en la clase A).")

    class Meta:
        ordering = ["codigo"]

    def __str__(self):
        return f"{self.nombre} ({self.unidad})"

    def clean(self):
        from django.core.exceptions import ValidationError

        if not (self.plazo_min_d <= self.plazo_probable_d <= self.plazo_max_d):
            raise ValidationError("El plazo debe cumplir mínimo ≤ más probable ≤ máximo.")


class Proveedor(models.Model):
    codigo = models.CharField(max_length=15, unique=True)
    nombre = models.CharField(max_length=80)
    rubro = models.CharField(max_length=40)
    insumos = models.ManyToManyField(Insumo, blank=True, related_name="proveedores")
    calificacion = models.DecimalField("calificación (%)", max_digits=5, decimal_places=1, null=True, blank=True)
    entrega_a_tiempo = models.DecimalField("a tiempo (%)", max_digits=5, decimal_places=1, null=True, blank=True)

    class Meta:
        ordering = ["rubro", "codigo"]
        verbose_name_plural = "proveedores"

    def __str__(self):
        return self.nombre


class Dosificacion(models.Model):
    """Lista de materiales: consumo de cada insumo por m³ de hormigón de una familia."""

    familia = models.ForeignKey(Familia, on_delete=models.CASCADE, related_name="dosificacion")
    insumo = models.ForeignKey(Insumo, on_delete=models.PROTECT)
    cantidad_por_m3 = models.DecimalField(max_digits=10, decimal_places=3)

    class Meta:
        unique_together = ("familia", "insumo")
        verbose_name = "dosificación (lista de materiales)"
        verbose_name_plural = "dosificaciones (listas de materiales)"

    def __str__(self):
        return f"{self.familia.codigo}: {self.cantidad_por_m3} {self.insumo.unidad} de {self.insumo.nombre} por m³"


class Parametro(models.Model):
    clave = models.SlugField(max_length=60, unique=True)
    valor = models.DecimalField(max_digits=14, decimal_places=4)
    unidad = models.CharField(max_length=20, blank=True)
    descripcion = models.CharField("descripción", max_length=200)
    fuente = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["clave"]
        verbose_name = "parámetro"

    def __str__(self):
        return f"{self.clave} = {self.valor} {self.unidad}"

    def clean(self):
        """Rango permitido de cada parámetro (corrección del defecto BUG-11).

        Sin esta validación, un nivel de servicio de 1,5 hacía fallar todas las
        pantallas que calculan el punto de reorden.
        """
        from django.core.exceptions import ValidationError

        minimo, maximo, incluye_max = RANGOS_PARAMETROS.get(self.clave, (Decimal("0"), None, True))
        if self.valor is None:
            return
        fuera = self.valor < minimo or (maximo is not None and (self.valor > maximo if incluye_max else self.valor >= maximo))
        if fuera:
            tope = "" if maximo is None else (f" y {'como máximo' if incluye_max else 'menor que'} {maximo}")
            raise ValidationError({"valor": f"Valor fuera de rango para «{self.clave}»: debe ser al menos {minimo}{tope}."})


# Valores por defecto de los parámetros (se usan si la tabla está vacía)
PARAMETROS_DEFECTO = {
    "cambio-maquina-h": ("1.5", "h", "Duración del cambio de máquina en una pista", "Gerencia de Producción (sin cronometrar)"),
    "cambio-molde-h": ("0.5", "h", "Duración del cambio de molde de la extrusora", "Gerencia de Producción (sin cronometrar)"),
    "ciclo-pista-h": ("24", "h", "Ocupación de la pista por corrida hasta el destensado y corte", "Brief del sistema"),
    "ancho-corte-m": ("0", "m", "Ancho de cada corte del optimizador (incluido en el mínimo técnico hasta medirlo)", "Pendiente de campo"),
    "ancho-corte-regla-m": ("0.015", "m", "Ancho de corte de cada pieza que agrega la regla de combinación", "Capítulo V, 5.2.1.3"),
    "muestra-laboratorio-m": ("0", "m", "Longitud de muestra para laboratorio (incluida en el mínimo técnico)", "Pendiente de campo"),
    "nivel-servicio": ("0.95", "", "Nivel de servicio para el stock de seguridad", "Supuesto editable"),
    "camada-piezas": ("14", "piezas", "Piezas por camada de vigueta (hileras de la pista)", "Capítulo III"),
    "emergencia-camadas-comercial": ("10", "camadas", "Stock de emergencia para longitudes de 3,5 a 5,0 m", "Capítulo III"),
    "emergencia-camadas-mayor": ("5", "camadas", "Stock de emergencia para longitudes mayores de 5,0 m", "Capítulo III"),
    "rango-comercial-min-m": ("3.5", "m", "Longitud mínima del rango comercial", "Capítulo III"),
    "rango-comercial-max-m": ("5.0", "m", "Longitud máxima del rango comercial", "Capítulo III"),
    "norma-vp-24h-mpa": ("21", "MPa", "Resistencia mínima de la vigueta a 24 h", "Norma / laboratorio"),
    "norma-vp-28d-mpa": ("31", "MPa", "Resistencia mínima de la vigueta a 28 días", "Norma / laboratorio"),
    "costo-ml-vigueta-bs": ("13.58", "Bs/ml", "Costo de materiales por metro de vigueta", "Capítulo IV"),
    "costo-hora-mo-bs": ("24.88", "Bs/h", "Costo de la hora de mano de obra", "Gerencia"),
    "operarios-cambio": ("3", "personas", "Operarios que intervienen en un cambio (Tabla 1.1: 7.239 Bs ÷ 97 h ÷ 24,88)", "Capítulo I"),
    "plazo-comercial-vigueta-d": ("1", "días", "Plazo que ofrece el área comercial para vigueta", "Área comercial"),
    "plazo-comercial-premoldeado-d": ("15", "días", "Plazo que ofrece el área comercial para premoldeados", "Área comercial"),
    "abc-limite-a": ("80", "%", "Valor acumulado hasta el que un insumo es clase A", "Chapman (2006)"),
    "abc-limite-b": ("95", "%", "Valor acumulado hasta el que un insumo es clase B", "Chapman (2006)"),
    "reposicion-objetivo-veces": ("2", "veces", "Al reponer una longitud bajo su punto de reorden se produce hasta este múltiplo del punto de reorden", "Supuesto editable"),
    "ocupacion-minima-pct": ("70", "%", "Bajo esta ocupación de la hilera la propuesta sugiere esperar más pedidos o combinar la pista", "Supuesto editable"),
    "transferencia-premoldeado-mpa": ("21", "MPa", "Resistencia para destensar los premoldeados (ensayo de transferencia)", "Laboratorio (editable)"),
    "curado-corte-d": ("1", "días hábiles", "Curado, ensayo de transferencia y corte después del vaciado", "Capítulo V, 5.2.1.5"),
    "margen-premoldeado-d": ("2", "días hábiles", "Margen ante imprevistos en la fecha comprometida de premoldeados", "Capítulo V, 5.2.1.5"),
    "ordenes-minimas-plazo": ("10", "órdenes", "Órdenes recibidas a partir de las cuales el plazo real reemplaza a la estimación por tres puntos", "Capítulo V, 5.2.1.4"),
    "costo-pedir-bs": ("100", "Bs/pedido", "Costo de pedir (coordinar, pagar y recibir un pedido)", "Capítulo V, Tabla 5.11 (supuesto)"),
    "tasa-mantener-anual": ("0.15", "", "Costo anual de mantener, como fracción del precio", "Capítulo V, Tabla 5.11"),
    "dias-habiles-anio": ("313", "días", "Días hábiles al año (lunes a sábado)", "Capítulo V, Tabla 5.11"),
    "anio-base-pronostico": ("2025", "año", "Año cuyas doce ventas definen el nivel y los índices del pronóstico", "Capítulo V, 5.2.1.1"),
    "horizonte-pronostico-meses": ("15", "meses", "Meses que cubre el pronóstico y el programa maestro", "Capítulo V, Tabla 5.2"),
    "ml-por-corrida-vigueta": ("2272.75", "ml", "Metros lineales que produce en promedio una corrida de vigueta", "Capítulo V, Tabla 5.3"),
    "m3-por-corrida-vigueta": ("16.7", "m³", "Hormigón por corrida de vigueta (septiembre de 2026)", "Capítulo V, Tabla 5.4"),
    "corridas-premoldeado-mes": ("11", "corridas", "Corridas de premoldeado reservadas por mes (promedio 2025)", "Capítulo V, Tabla 5.3"),
    "ss-vigueta-ml": ("20100", "ml", "Stock de seguridad de vigueta (1,65 × RMSE del promedio móvil de dos meses)", "Capítulo V, 5.2.1.1"),
    "dias-reposicion-pt": ("2", "días hábiles", "Días de demanda que cubre el punto de reorden de cada longitud (producir y cortar)", "Capítulo V, 5.2.1.4 d"),
    "ventana-secuenciacion-d": ("14", "días", "Ventana de agrupamiento de la regla de secuenciación (dos semanas)", "Capítulo V, Tabla 5.5"),
    "unidades-alta-rotacion": ("500", "piezas", "Una longitud es de alta rotación si se produjeron más piezas que esto en el año base", "Capítulo V, 5.2.1.3"),
    "tope-ajuste-longitud-pct": ("5", "%", "Lo máximo que la regla de combinación puede cambiar en el año la producción de una longitud", "Capítulo V, 5.2.1.3"),
    "dias-demanda-rop": ("90", "días", "Ventana de días de consumo usada para d̄ y σd", "Supuesto editable"),
}


D = Decimal
# (mínimo, máximo, ¿el máximo es admisible?). Los parámetros no listados solo exigen valor ≥ 0.
RANGOS_PARAMETROS = {
    "nivel-servicio": (D("0.5"), D("1"), False),
    "abc-limite-a": (D("1"), D("100"), True),
    "abc-limite-b": (D("1"), D("100"), True),
    "ocupacion-minima-pct": (D("0"), D("100"), True),
    "camada-piezas": (D("1"), None, True),
    "dias-demanda-rop": (D("7"), D("365"), True),
    "reposicion-objetivo-veces": (D("1"), D("10"), True),
    "ciclo-pista-h": (D("1"), D("72"), True),
    "rango-comercial-max-m": (D("0.5"), D("10"), True),
    "rango-comercial-min-m": (D("0.5"), D("10"), True),
    "curado-corte-d": (D("0"), D("10"), True),
    "ordenes-minimas-plazo": (D("1"), D("100"), True),
    "tasa-mantener-anual": (D("0.01"), D("1"), True),
    "anio-base-pronostico": (D("2000"), D("2100"), True),
    "horizonte-pronostico-meses": (D("1"), D("36"), True),
    "ventana-secuenciacion-d": (D("1"), D("31"), True),
    "tope-ajuste-longitud-pct": (D("0"), D("100"), True),
    "ml-por-corrida-vigueta": (D("1"), None, True),
    "m3-por-corrida-vigueta": (D("0.1"), None, True),
    "dias-habiles-anio": (D("250"), D("365"), True),
    "margen-premoldeado-d": (D("0"), D("15"), True),
}


def longitud_maxima_fabricable(producto):
    """Longitud útil más larga entre las pistas donde se fabrica la familia (pista − mínimo técnico)."""
    pistas = list(producto.familia.pistas.values_list("longitud_m", flat=True))
    if not pistas:
        return None
    return max(pistas) - producto.familia.minimo_tecnico_m


def validar_longitud(producto, longitud):
    """Mensaje de error si la longitud no se puede fabricar para el producto, o None si es válida."""
    if longitud is None:
        return None
    if longitud <= 0:
        return "La longitud debe ser mayor que cero."
    if not producto.admite_longitud(longitud):
        return f"{producto.codigo} se fabrica entre {producto.longitud_min_m or '—'} y {producto.longitud_max_m or '—'} m."
    maxima = longitud_maxima_fabricable(producto)
    if maxima is not None and longitud > maxima:
        return f"Una pieza de {longitud} m no cabe en la pista: la longitud útil máxima para {producto.familia.codigo} es {maxima} m."
    return None


def entero_no_negativo(valor, etiqueta="La cantidad"):
    """Convierte lo que escribió el usuario en un entero ≥ 0 o lanza ValueError con un mensaje en español."""
    texto = str(valor if valor is not None else "").strip()
    if texto == "":
        return 0
    try:
        numero = int(texto)
    except ValueError:
        raise ValueError(f"{etiqueta} debe ser un número entero (se escribió «{texto}»).") from None
    if numero < 0:
        raise ValueError(f"{etiqueta} no puede ser negativa.")
    return numero


def def_entero(texto, defecto):
    """Entero desde la URL; si no es válido, el valor por defecto (evita errores 500 por parámetros mal escritos)."""
    try:
        return int(texto)
    except (TypeError, ValueError):
        return defecto


def def_fecha(texto, defecto):
    """Fecha ISO desde la URL; si no es válida, el valor por defecto."""
    from datetime import date

    try:
        return date.fromisoformat(texto) if texto else defecto
    except ValueError:
        return defecto


def param(clave, defecto=None):
    """Devuelve el valor de un parámetro como Decimal (o el valor por defecto)."""
    try:
        return Parametro.objects.get(clave=clave).valor
    except Parametro.DoesNotExist:
        if clave in PARAMETROS_DEFECTO:
            return Decimal(PARAMETROS_DEFECTO[clave][0])
        if defecto is None:
            raise
        return Decimal(str(defecto))
