from django import forms
from django.forms import inlineformset_factory

from apps.catalogo.models import Producto, validar_longitud

from .models import CambioFecha, Cliente, LineaPedido, Pedido


class PedidoForm(forms.ModelForm):
    cliente_codigo = forms.CharField(
        label="Código de cliente", max_length=20,
        help_text="Solo el código (p. ej. CLI-0042). Si no existe se crea.",
    )

    class Meta:
        model = Pedido
        fields = ["codigo", "fecha_confirmacion", "fecha_solicitada", "observacion"]
        widgets = {
            "fecha_confirmacion": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_solicitada": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["cliente_codigo"].initial = self.instance.cliente.codigo
        for f in self.fields.values():
            f.widget.attrs.setdefault("class", "form-control")
        self.fields["codigo"].widget.attrs["placeholder"] = "SO131841"

    def clean_codigo(self):
        return self.cleaned_data["codigo"].strip().upper()

    def clean(self):
        datos = super().clean()
        if datos.get("fecha_solicitada") and datos.get("fecha_confirmacion") and \
                datos["fecha_solicitada"] < datos["fecha_confirmacion"]:
            self.add_error("fecha_solicitada", "La fecha solicitada no puede ser anterior a la confirmación.")
        return datos

    def save(self, commit=True):
        cliente, _ = Cliente.objects.get_or_create(codigo=self.cleaned_data["cliente_codigo"].strip().upper())
        self.instance.cliente = cliente
        return super().save(commit)


class LineaPedidoForm(forms.ModelForm):
    class Meta:
        model = LineaPedido
        fields = ["producto", "longitud_m", "cantidad"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["producto"].queryset = Producto.objects.filter(activo=True).select_related("familia")
        for f in self.fields.values():
            f.widget.attrs.setdefault("class", "form-control form-control-sm")
        self.fields["longitud_m"].widget.attrs["step"] = "0.01"

    def clean(self):
        datos = super().clean()
        producto, longitud = datos.get("producto"), datos.get("longitud_m")
        if producto and longitud is not None:
            error = validar_longitud(producto, longitud)  # BUG-01: longitud ≤ 0 o mayor que la pista
            if error:
                self.add_error("longitud_m", error)
        if datos.get("cantidad") == 0:
            self.add_error("cantidad", "La cantidad debe ser mayor que cero.")
        return datos


LineasFormSet = inlineformset_factory(
    Pedido, LineaPedido, form=LineaPedidoForm, extra=3, can_delete=True, min_num=1, validate_min=True
)


class ConsultaCapacidadForm(forms.Form):
    producto = forms.ModelChoiceField(Producto.objects.filter(activo=True), widget=forms.Select(attrs={"class": "form-select"}))
    longitud = forms.DecimalField(max_digits=5, decimal_places=2, widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}))
    cantidad = forms.IntegerField(min_value=1, widget=forms.NumberInput(attrs={"class": "form-control"}))

    def clean(self):
        datos = super().clean()  # BUG-02: la consulta no validaba el rango del producto
        producto, longitud = datos.get("producto"), datos.get("longitud")
        if producto and longitud is not None:
            error = validar_longitud(producto, longitud)
            if error:
                self.add_error("longitud", error)
        return datos


class CambioFechaForm(forms.Form):
    """Cambio de la fecha comprometida: el motivo es obligatorio y de una lista cerrada."""

    fecha_nueva = forms.DateField(label="Nueva fecha comprometida",
                                  widget=forms.DateInput(attrs={"type": "date", "class": "form-control form-control-sm"}),
                                  error_messages={"required": "Indique la nueva fecha.", "invalid": "La fecha no es válida."})
    motivo = forms.ChoiceField(label="Motivo", choices=[("", "— elija el motivo —")] + CambioFecha.MOTIVOS,
                               widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
                               error_messages={"required": "Indique el motivo del cambio de fecha."})
    detalle = forms.CharField(label="Detalle", required=False, max_length=200,
                              widget=forms.TextInput(attrs={"class": "form-control form-control-sm",
                                                            "placeholder": "Obligatorio si el motivo es «Otro»"}))

    def clean(self):
        datos = super().clean()
        if datos.get("motivo") == CambioFecha.OTRO and not (datos.get("detalle") or "").strip():
            raise forms.ValidationError("Con el motivo «Otro» debe describir la causa del cambio.")
        return datos
