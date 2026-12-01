from collections import defaultdict

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.catalogo.models import Insumo, param
from apps.cuentas import roles as R

from . import servicios
from .forms import AjusteForm, AjustePTForm, IngresoForm, OrdenCompraForm, PlazoLoteForm
from .models import MovimientoProductoTerminado, OrdenCompra, saldo_insumo


@R.rol_requerido(R.VER_INVENTARIO)
def insumos(request):
    if not any(i.clase_abc for i in Insumo.objects.all()):
        servicios.clasificar_abc(guardar=True)
    filas = [servicios.politica_insumo(ins) for ins in Insumo.objects.all()]
    filas.sort(key=lambda f: (f["clase"], f["insumo"].codigo))
    return render(request, "inventario/insumos.html", {"filas": filas})


@R.rol_requerido(R.VER_INVENTARIO)
def insumo(request, pk):
    ins = get_object_or_404(Insumo, pk=pk)
    form = PlazoLoteForm(request.POST or None, instance=Insumo.objects.get(pk=pk))  # instancia aparte: un POST inválido no altera el cálculo
    puede_editar = R.tiene_rol(request.user, [R.GERENCIA])
    if request.method == "POST" and puede_editar:
        if form.is_valid():
            form.save()
            messages.success(request, "Parámetros del modelo de inventario actualizados (quedan en la auditoría).")
            return redirect("inventario:insumo", pk=pk)
        messages.error(request, "Revise los parámetros: " + "; ".join(e for l in form.errors.values() for e in l))
    politica = servicios.politica_insumo(ins)
    sensibilidad = []
    if politica["clase"] == "A" and politica["ROP"] is not None:
        from apps.optimizacion import inventarios as calc

        for m in (1, 2, 3):
            if float(ins.plazo_min_d) <= m <= float(ins.plazo_max_d):
                L, _ = calc.plazo_tres_puntos(ins.plazo_min_d, m, ins.plazo_max_d)
                sensibilidad.append({"m": m, "L": L, "ROP": politica["d"] * L + politica["SS"]})
    return render(request, "inventario/insumo.html", {
        "ins": ins, "saldo": saldo_insumo(ins), "rop": servicios.punto_reorden_insumo(ins), "p": politica,
        "sensibilidad": sensibilidad, "form": form, "puede_editar": puede_editar,
        "ordenes_minimas": int(param("ordenes-minimas-plazo")),
        "lotes": ins.lotes.select_related("proveedor", "orden_compra").order_by("-fecha_ingreso", "-id")[:50],
        "movimientos": ins.movimientos.select_related("lote", "corrida", "usuario").order_by("-fecha", "-id")[:100],
        "ordenes": ins.ordenes.select_related("proveedor")[:20],
    })


@R.rol_requerido(R.EDITAR_INVENTARIO)
def ingreso(request):
    form = IngresoForm(request.POST or None, initial={"fecha": timezone.localdate(), "insumo": request.GET.get("insumo"),
                                                       "orden_compra": request.GET.get("oc")})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        lote = servicios.registrar_ingreso(d["insumo"], d["cantidad"], request.user, d["proveedor"] or
                                           (d["orden_compra"].proveedor if d["orden_compra"] else None),
                                           d["guia"], d["fecha"], d["orden_compra"])
        messages.success(request, f"Ingreso registrado: lote {lote.codigo}, {lote.cantidad} {lote.insumo.unidad}.")
        return redirect("inventario:insumo", pk=lote.insumo_id)
    return render(request, "inventario/ingreso.html", {"form": form})


@R.rol_requerido(R.EDITAR_INVENTARIO)
def ajuste(request):
    form = AjusteForm(request.POST if "mp" in request.POST else None)
    form_pt = AjustePTForm(request.POST if "pt" in request.POST else None)
    if request.method == "POST":
        try:
            if "mp" in request.POST and form.is_valid():
                d = form.cleaned_data
                antes = saldo_insumo(d["insumo"])
                servicios.ajustar_por_conteo(d["insumo"], d["saldo_fisico"], request.user, d["observacion"])
                messages.success(request, f"Saldo de {d['insumo'].nombre}: {antes} → {d['saldo_fisico']}.")
                return redirect("inventario:ajuste")
            if "pt" in request.POST and form_pt.is_valid():
                d = form_pt.cleaned_data
                servicios.ajustar_pt(d["producto"], d["longitud"], d["ubicacion"], d["conteo"], request.user)
                messages.success(request, "Conteo de producto terminado registrado.")
                return redirect("inventario:ajuste")
        except ValueError as exc:
            messages.error(request, str(exc))
    return render(request, "inventario/ajuste.html", {"form": form, "form_pt": form_pt})


@R.rol_requerido(R.ORDENES_COMPRA)
def ordenes(request):
    puede_crear = R.tiene_rol(request.user, [R.GERENCIA])
    form = OrdenCompraForm(request.POST or None, initial={"fecha_pedido": timezone.localdate()})
    if request.method == "POST" and puede_crear and form.is_valid():
        oc = form.save(commit=False)
        oc.registrado_por = request.user
        oc.save()
        messages.success(request, f"Orden {oc.codigo} registrada con fecha de pedido {oc.fecha_pedido:%d/%m/%Y}.")
        return redirect("inventario:ordenes")
    qs = OrdenCompra.objects.select_related("insumo", "proveedor")
    plazos = defaultdict(list)
    for oc in qs:
        if oc.plazo_dias is not None:
            plazos[oc.insumo.nombre].append(oc.plazo_dias)
    resumen = [{"insumo": k, "n": len(v), "media": round(sum(v) / len(v), 1), "min": min(v), "max": max(v)} for k, v in plazos.items()]
    return render(request, "inventario/ordenes.html", {"ordenes": qs[:100], "form": form, "puede_crear": puede_crear,
                                                       "puede_recibir": R.tiene_rol(request.user, R.EDITAR_INVENTARIO),
                                                       "resumen": resumen})


@R.rol_requerido(R.VER_INVENTARIO)
def abc(request):
    filas = servicios.clasificar_abc(guardar=True)
    politicas = [servicios.politica_insumo(f["insumo"]) for f in filas]
    rop = [{"insumo": f["insumo"], **servicios.punto_reorden_insumo(f["insumo"])} for f in filas]
    return render(request, "inventario/abc.html", {"filas": filas, "politicas": politicas, "rop": rop})


@R.rol_requerido(R.VER_PT)
def pt(request):
    from apps.produccion.planificacion import participacion_ventas

    return render(request, "inventario/pt.html", {
        "filas": servicios.resumen_pt(), "ss_ml": param("ss-vigueta-ml"), "dias_pt": param("dias-reposicion-pt"),
        "origen": participacion_ventas()[1],
        "movimientos": MovimientoProductoTerminado.objects.select_related("producto", "corrida", "despacho__pedido")
        .order_by("-fecha", "-id")[:40],
    })


@R.rol_requerido(R.VER_PT)
def patio(request):
    """Esquema del patio: filas F1 a F6 con bloques por producto y longitud."""
    filas = {f"F{i}": [] for i in range(1, 7)}
    for item in servicios.resumen_pt():
        for ub, cant in item["ubicaciones"].items():
            filas[ub].append({**item, "cantidad_ub": cant})
    for ub in filas:
        filas[ub].sort(key=lambda x: (x["producto"].codigo, -x["longitud"]))
    colores = {}
    paleta = ["#1f6f8b", "#e07a1f", "#3a9d5d", "#b23a48", "#6c4ab6", "#c49a00", "#2b8a9e", "#8d5a3b", "#4a7bd0", "#7a7a7a"]
    for item in servicios.resumen_pt():
        colores.setdefault(item["producto"].codigo, paleta[len(colores) % len(paleta)])
    for ub in filas:
        for b in filas[ub]:
            b["color"] = colores[b["producto"].codigo]
    return render(request, "inventario/patio.html", {"filas": filas, "colores": colores, "hoy": timezone.localdate()})
