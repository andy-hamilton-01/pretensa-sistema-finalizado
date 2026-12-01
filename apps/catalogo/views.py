from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render

from apps.cuentas import roles as R

from .models import Familia, Insumo, Parametro, Pista, Producto


@R.rol_requerido(R.VER_PARAMETROS)
def parametros(request):
    """Parámetros editables. Solo el Administrador puede modificarlos."""
    puede_editar = R.tiene_rol(request.user, [R.ADMIN])
    if request.method == "POST" and puede_editar:
        cambios = 0
        for p in Parametro.objects.all():
            nuevo = request.POST.get(f"p_{p.pk}")
            if nuevo is None:
                continue
            try:
                texto = nuevo.strip().replace(" ", "")
                if "," in texto and "." in texto:  # 2.272,75 (separador de miles y coma decimal)
                    texto = texto.replace(".", "")
                elif texto.count(".") == 1 and len(texto.split(".")[1]) == 3 and abs(Decimal(texto.replace(".", ""))) >= 1000:
                    texto = texto.replace(".", "")  # 20.500: punto de miles, como se escribe en Bolivia
                valor = Decimal(texto.replace(",", "."))
                if not valor.is_finite():
                    raise InvalidOperation
            except InvalidOperation:
                messages.error(request, f"Valor inválido para {p.clave}.")
                continue
            if valor != p.valor:
                anterior, p.valor = p.valor, valor
                try:
                    p.full_clean()  # BUG-11: rango permitido de cada parámetro
                except ValidationError as exc:
                    p.valor = anterior
                    messages.error(request, " ".join(exc.message_dict.get("valor", exc.messages)))
                    continue
                p.save()
                cambios += 1
        messages.success(request, f"Se actualizaron {cambios} parámetros.")
        return redirect("catalogo:parametros")
    parametros = list(Parametro.objects.all())
    for p in parametros:  # sin separador de miles para que el valor se pueda volver a guardar tal cual
        p.valor_txt = format(p.valor.normalize(), "f")
    return render(request, "catalogo/parametros.html", {
        "parametros": parametros,
        "puede_editar": puede_editar,
        "productos": Producto.objects.select_related("familia", "molde"),
        "pistas": Pista.objects.prefetch_related("familias"),
        "familias": Familia.objects.select_related("maquina").prefetch_related("dosificacion__insumo"),
        "insumos": Insumo.objects.all(),
    })
