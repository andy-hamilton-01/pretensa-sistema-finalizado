import re

from django import forms
from django.utils import timezone

from apps.catalogo.models import Pista, Producto

from .models import Ensayo, EventoCambio


class Fecha(forms.DateInput):
    input_type = "date"

    def __init__(self, **kw):
        super().__init__(format="%Y-%m-%d", attrs={"class": "form-control"}, **kw)


class GenerarProgramaForm(forms.Form):
    desde = forms.DateField(label="Programar desde", widget=Fecha())
    reponer_stock = forms.BooleanField(
        label="Incluir reposición de viguetas bajo el stock de emergencia", required=False, initial=True)
    relleno = forms.BooleanField(
        label="Rellenar el sobrante de las corridas de vigueta con longitudes de stock (rango VP 1)",
        required=False, initial=True)


class CorteForm(forms.Form):
    producto = forms.ModelChoiceField(Producto.objects.filter(activo=True), widget=forms.Select(attrs={"class": "form-select"}))
    pista = forms.ModelChoiceField(Pista.objects.all(), widget=forms.Select(attrs={"class": "form-select"}))
    hileras = forms.IntegerField(min_value=1, max_value=20, required=False,
                                 help_text="Vacío = hileras del producto.", widget=forms.NumberInput(attrs={"class": "form-control"}))
    demanda = forms.CharField(
        label="Demanda (una línea por longitud: «longitud × piezas»)",
        widget=forms.Textarea(attrs={"class": "form-control font-monospace", "rows": 8, "placeholder": "4,50 x 2\n4,33 x 26"}),
    )
    relleno = forms.CharField(
        label="Rellenar el sobrante con estas longitudes de stock (opcional)", required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "2,50; 3,00; 3,50; 4,00"}),
    )

    def clean_demanda(self):
        filas = []
        for n, linea in enumerate(self.cleaned_data["demanda"].splitlines(), 1):
            linea = linea.strip()
            if not linea:
                continue
            m = re.match(r"^\s*([\d.,]+)\s*[x×*]\s*(\d+)\s*$", linea, re.I)
            if not m:
                raise forms.ValidationError(f"Línea {n}: use el formato «4,33 x 26».")
            longitud = float(m.group(1).replace(",", "."))
            if longitud <= 0:
                raise forms.ValidationError(f"Línea {n}: la longitud debe ser positiva.")
            filas.append((longitud, int(m.group(2))))
        if not filas:
            raise forms.ValidationError("Ingrese al menos una longitud.")
        return filas

    def clean_relleno(self):
        texto = self.cleaned_data.get("relleno") or ""
        valores = []
        for parte in re.split(r"[;\s]+", texto.strip()):
            if parte:
                try:
                    valores.append(float(parte.replace(",", ".")))
                except ValueError:
                    raise forms.ValidationError(f"«{parte}» no es una longitud válida.")
        return valores


class CierreCorridaForm(forms.Form):
    remanente_por_hilera = forms.DecimalField(
        label="Remanente medido por hilera (m)", min_value=0, max_digits=6, decimal_places=2,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}))
    ml_observados = forms.DecimalField(label="Metros de producto observado", min_value=0, initial=0, max_digits=8,
                                       decimal_places=2, widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}))
    ubicacion = forms.ChoiceField(label="Ubicación en el patio", choices=[(f"F{i}", f"Fila F{i}") for i in range(1, 7)],
                                  widget=forms.Select(attrs={"class": "form-select"}))
    resistencia_transferencia = forms.DecimalField(
        label="Ensayo de transferencia (MPa)", required=False, min_value=0, max_value=100, max_digits=5, decimal_places=2,
        help_text="Resistencia a 24 h antes de destensar. Si ya se registró, puede dejarse vacío.",
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.1"}))


class EnsayoForm(forms.ModelForm):
    """Ensayo de resistencia ligado a su corrida (BUG-07: rango físico y fecha coherente)."""

    MPA_MAXIMO = 100

    def __init__(self, *args, corrida=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.corrida = corrida

    def clean_resistencia_mpa(self):
        mpa = self.cleaned_data["resistencia_mpa"]
        if mpa is not None and not (0 < mpa <= self.MPA_MAXIMO):
            raise forms.ValidationError(f"La resistencia debe ser mayor que 0 y como máximo {self.MPA_MAXIMO} MPa.")
        return mpa

    def clean_fecha(self):
        fecha = self.cleaned_data["fecha"]
        if fecha and self.corrida and fecha < self.corrida.fecha:
            raise forms.ValidationError(f"El ensayo no puede ser anterior al vaciado de la corrida ({self.corrida.fecha:%d/%m/%Y}).")
        if fecha and fecha > timezone.localdate():
            raise forms.ValidationError("La fecha del ensayo no puede ser futura.")
        return fecha

    class Meta:
        model = Ensayo
        fields = ["edad", "fecha", "resistencia_mpa"]
        widgets = {"edad": forms.Select(attrs={"class": "form-select"}), "fecha": Fecha(),
                   "resistencia_mpa": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"})}


class EventoCambioForm(forms.ModelForm):
    MAX_HORAS = 24

    class Meta:
        model = EventoCambio
        fields = ["pista", "tipo", "sentido", "inicio", "fin", "observacion"]
        widgets = {
            "pista": forms.Select(attrs={"class": "form-select"}), "tipo": forms.Select(attrs={"class": "form-select"}),
            "sentido": forms.TextInput(attrs={"class": "form-control", "placeholder": "viguetera → extrusora"}),
            "inicio": forms.DateTimeInput(attrs={"type": "datetime-local", "class": "form-control"}, format="%Y-%m-%dT%H:%M"),
            "fin": forms.DateTimeInput(attrs={"type": "datetime-local", "class": "form-control"}, format="%Y-%m-%dT%H:%M"),
            "observacion": forms.TextInput(attrs={"class": "form-control"}),
        }

    def clean(self):
        datos = super().clean()
        if datos.get("inicio") and datos.get("fin") and datos["fin"] <= datos["inicio"]:
            self.add_error("fin", "El fin debe ser posterior al inicio.")
        if datos.get("fin") and datos["fin"] > timezone.now() + timezone.timedelta(minutes=5):
            self.add_error("fin", "No se pueden registrar cambios en el futuro.")
        if datos.get("inicio") and datos.get("fin") and datos["fin"] - datos["inicio"] > timezone.timedelta(hours=self.MAX_HORAS):
            self.add_error("fin", f"Un cambio no puede durar más de {self.MAX_HORAS} h; revise las fechas.")  # BUG-13
        return datos


class VentaMensualForm(forms.Form):
    """Registro de la venta mensual de vigueta (ml) para actualizar el pronóstico y la señal de rastreo."""

    anio = forms.IntegerField(label="Año", min_value=2000, max_value=2100,
                              widget=forms.NumberInput(attrs={"class": "form-control form-control-sm"}))
    mes = forms.IntegerField(label="Mes", min_value=1, max_value=12,
                             widget=forms.NumberInput(attrs={"class": "form-control form-control-sm"}))
    ml = forms.DecimalField(label="Venta (ml)", min_value=0, max_digits=12, decimal_places=2, required=False,
                            widget=forms.NumberInput(attrs={"class": "form-control form-control-sm", "step": "0.01"}),
                            help_text="Vacío: se calcula con los despachos de vigueta del mes.")


class CapacidadForm(forms.Form):
    """Nueva capacidad vigente: la anterior se cierra el día previo."""

    corridas_dia_planta = forms.IntegerField(label="Corridas/día de la planta", required=False, min_value=1, max_value=20,
                                             widget=forms.NumberInput(attrs={"class": "form-control form-control-sm"}),
                                             help_text="Vacío: sin límite de planta.")
    corridas_dia_viguetera = forms.IntegerField(label="Viguetera", min_value=0, max_value=10,
                                                widget=forms.NumberInput(attrs={"class": "form-control form-control-sm"}))
    corridas_dia_extrusora = forms.IntegerField(label="Extrusora", min_value=0, max_value=10,
                                                widget=forms.NumberInput(attrs={"class": "form-control form-control-sm"}))
    vigente_desde = forms.DateField(label="Vigente desde",
                                    widget=forms.DateInput(attrs={"type": "date", "class": "form-control form-control-sm"}))
    observacion = forms.CharField(label="Observación", required=False, max_length=200,
                                  widget=forms.TextInput(attrs={"class": "form-control form-control-sm"}))

    def clean(self):
        datos = super().clean()
        if datos.get("corridas_dia_viguetera") == 0 and datos.get("corridas_dia_extrusora") == 0:
            raise forms.ValidationError("Al menos una máquina debe tener capacidad.")
        return datos
