from django import forms
from django.utils import timezone

from apps.catalogo.models import Insumo, Producto, Proveedor, validar_longitud

from .models import OrdenCompra

W = {"class": "form-control"}
S = {"class": "form-select"}


class IngresoForm(forms.Form):
    insumo = forms.ModelChoiceField(Insumo.objects.all(), widget=forms.Select(attrs=S))
    proveedor = forms.ModelChoiceField(Proveedor.objects.all(), required=False, widget=forms.Select(attrs=S))
    orden_compra = forms.ModelChoiceField(
        OrdenCompra.objects.filter(estado=OrdenCompra.PENDIENTE), required=False, widget=forms.Select(attrs=S),
        help_text="Al recibir una orden se registra el plazo real de reposición.")
    cantidad = forms.DecimalField(min_value=0.01, max_digits=12, decimal_places=2, widget=forms.NumberInput(attrs={**W, "step": "0.01"}))
    guia = forms.CharField(label="Guía de remisión", required=False, max_length=40, widget=forms.TextInput(attrs=W))
    fecha = forms.DateField(widget=forms.DateInput(attrs={**W, "type": "date"}, format="%Y-%m-%d"))

    def clean(self):
        datos = super().clean()
        oc = datos.get("orden_compra")
        if oc and datos.get("insumo") and oc.insumo_id != datos["insumo"].pk:
            self.add_error("orden_compra", "La orden de compra es de otro insumo.")
        if oc and datos.get("fecha") and datos["fecha"] < oc.fecha_pedido:
            self.add_error("fecha", "La recepción no puede ser anterior al pedido.")
        if datos.get("fecha") and datos["fecha"] > timezone.localdate():  # BUG-08
            self.add_error("fecha", "No se puede registrar el ingreso de material que todavía no llegó (fecha futura).")
        return datos


class AjusteForm(forms.Form):
    insumo = forms.ModelChoiceField(Insumo.objects.all(), widget=forms.Select(attrs=S))
    saldo_fisico = forms.DecimalField(label="Saldo contado", min_value=0, max_digits=12, decimal_places=2,
                                      widget=forms.NumberInput(attrs={**W, "step": "0.01"}))
    observacion = forms.CharField(required=False, max_length=200, widget=forms.TextInput(attrs=W))


class AjustePTForm(forms.Form):
    producto = forms.ModelChoiceField(Producto.objects.all(), widget=forms.Select(attrs=S))
    longitud = forms.DecimalField(max_digits=5, decimal_places=2, widget=forms.NumberInput(attrs={**W, "step": "0.01"}))
    ubicacion = forms.ChoiceField(choices=[(f"F{i}", f"F{i}") for i in range(1, 7)], widget=forms.Select(attrs=S))
    conteo = forms.IntegerField(min_value=0, widget=forms.NumberInput(attrs=W))

    def clean(self):
        datos = super().clean()  # BUG-09: longitud negativa o fuera del rango del producto
        if datos.get("producto") and datos.get("longitud") is not None:
            error = validar_longitud(datos["producto"], datos["longitud"])
            if error:
                self.add_error("longitud", error)
        return datos


class OrdenCompraForm(forms.ModelForm):
    class Meta:
        model = OrdenCompra
        fields = ["codigo", "insumo", "proveedor", "cantidad", "fecha_pedido"]
        widgets = {"codigo": forms.TextInput(attrs=W), "insumo": forms.Select(attrs=S), "proveedor": forms.Select(attrs=S),
                   "cantidad": forms.NumberInput(attrs=W),
                   "fecha_pedido": forms.DateInput(attrs={**W, "type": "date"}, format="%Y-%m-%d")}

    def clean_cantidad(self):  # BUG-03
        cantidad = self.cleaned_data["cantidad"]
        if cantidad is not None and cantidad <= 0:
            raise forms.ValidationError("La cantidad debe ser mayor que cero.")
        return cantidad

    def clean_fecha_pedido(self):  # BUG-03
        fecha = self.cleaned_data["fecha_pedido"]
        if fecha and fecha > timezone.localdate():
            raise forms.ValidationError("La fecha de pedido no puede ser futura: el plazo se mide desde un pedido real.")
        return fecha


class PlazoLoteForm(forms.ModelForm):
    """La gerencia ajusta el plazo por tres puntos, el lote adoptado, el almacén y el umbral (Cuadro 5.2)."""

    class Meta:
        model = Insumo
        fields = ["plazo_min_d", "plazo_probable_d", "plazo_max_d", "lote_adoptado", "capacidad_almacen", "umbral_gerencia"]
        widgets = {f: forms.NumberInput(attrs={"class": "form-control form-control-sm", "step": "any", "min": "0"})
                   for f in fields}

    def clean(self):
        datos = super().clean()
        for campo in self.Meta.fields:
            v = datos.get(campo)
            if v is not None and v < 0:
                self.add_error(campo, "No puede ser negativo.")
        a, m, b = datos.get("plazo_min_d"), datos.get("plazo_probable_d"), datos.get("plazo_max_d")
        if None not in (a, m, b) and not (a <= m <= b):
            raise forms.ValidationError("El plazo debe cumplir mínimo ≤ más probable ≤ máximo.")
        if datos.get("lote_adoptado") is not None and datos["lote_adoptado"] == 0:
            self.add_error("lote_adoptado", "El lote debe ser mayor que cero (o déjelo vacío para usar el sugerido).")
        return datos
