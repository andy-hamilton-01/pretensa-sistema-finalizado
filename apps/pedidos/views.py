from datetime import timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.catalogo.models import Pista
from apps.cuentas import roles as R
from apps.inventario import servicios as inv
from apps.produccion import servicios as prod
from apps.produccion.models import Corrida

from . import servicios
from .forms import ConsultaCapacidadForm, LineasFormSet, PedidoForm
from .models import Pedido


@R.rol_requerido(R.VER_PEDIDOS)
def lista(request):
    qs = Pedido.objects.select_related("cliente").prefetch_related("lineas", "despachos")
    estado = request.GET.get("estado", "")
    q = request.GET.get("q", "").strip()
    if estado:
        qs = qs.filter(estado=estado)
    if q:
        qs = qs.filter(codigo__icontains=q) | qs.filter(cliente__codigo__icontains=q)
    pedidos = list(qs)
    if request.GET.get("atrasados"):
        pedidos = [p for p in pedidos if p.atrasado]
    pagina = Paginator(pedidos, 25).get_page(request.GET.get("page"))
    return render(request, "pedidos/lista.html", {
        "pagina": pagina, "estados": Pedido.ESTADOS, "estado": estado, "q": q,
        "atrasados": bool(request.GET.get("atrasados")), "indicadores": servicios.indicadores_cumplimiento(),
        "puede_crear": R.tiene_rol(request.user, R.EDITAR_PEDIDOS),
    })


def _lineas_de(formset):
    lineas = []
    for f in formset.forms:
        if f.cleaned_data and not f.cleaned_data.get("DELETE") and f.cleaned_data.get("producto"):
            lineas.append({"producto": f.cleaned_data["producto"], "longitud": f.cleaned_data["longitud_m"],
                           "cantidad": f.cleaned_data["cantidad"]})
    return lineas


@R.rol_requerido(R.EDITAR_PEDIDOS)
def crear(request, pk=None):
    pedido = get_object_or_404(Pedido, pk=pk) if pk else Pedido()
    if pk and pedido.estado not in (Pedido.CONFIRMADO,):
        messages.warning(request, "Solo se pueden editar pedidos en estado Confirmado (aún sin programar).")
        return redirect("pedidos:detalle", pk=pk)
    promesa = None
    form = PedidoForm(request.POST or None, instance=pedido)
    formset = LineasFormSet(request.POST or None, instance=pedido, prefix="lineas")
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        lineas = _lineas_de(formset)
        try:
            promesa = servicios.promesa_entrega(lineas, form.cleaned_data["fecha_confirmacion"],
                                                excluir_pedido=pedido.pk)
        except ValueError as exc:
            messages.error(request, str(exc))
        if promesa and "guardar" in request.POST:
            elegida = request.POST.get("fecha_comprometida") or ""
            with transaction.atomic():
                pedido = form.save(commit=False)
                if not pedido.pk:
                    pedido.creado_por = request.user
                pedido.save()
                formset.instance = pedido
                formset.save()
                res = servicios.comprometer(pedido)
                if elegida:
                    fecha = timezone.datetime.fromisoformat(elegida).date()
                    if fecha < res["fecha"]:
                        messages.warning(request, f"La fecha {fecha:%d/%m/%Y} no respeta la capacidad; se comprometió "
                                                  f"la fecha factible {res['fecha']:%d/%m/%Y}.")
                    else:
                        pedido.fecha_comprometida = fecha
                        pedido.save(update_fields=["fecha_comprometida"])
            messages.success(request, f"Pedido {pedido.codigo} registrado. Fecha comprometida: "
                                      f"{pedido.fecha_comprometida:%d/%m/%Y}.")
            return redirect("pedidos:detalle", pk=pedido.pk)
    return render(request, "pedidos/form.html", {"form": form, "formset": formset, "promesa": promesa, "pedido": pedido})


@R.rol_requerido(R.VER_PEDIDOS)
def detalle(request, pk):
    pedido = get_object_or_404(Pedido.objects.select_related("cliente", "creado_por"), pk=pk)
    lineas = pedido.lineas.select_related("producto")
    corridas = Corrida.objects.filter(piezas__linea_pedido__pedido=pedido).distinct().select_related("pista", "producto")
    if request.method == "POST" and "recalcular" in request.POST and R.tiene_rol(request.user, R.EDITAR_PEDIDOS):
        if pedido.estado == Pedido.CONFIRMADO:
            res = servicios.comprometer(pedido)
            messages.success(request, f"Promesa recalculada: {res['fecha']:%d/%m/%Y}.")
        return redirect("pedidos:detalle", pk=pk)
    return render(request, "pedidos/detalle.html", {
        "pedido": pedido, "lineas": lineas, "corridas": corridas, "despachos": pedido.despachos.prefetch_related("lineas__linea__producto"),
        "puede_editar": R.tiene_rol(request.user, R.EDITAR_PEDIDOS) and pedido.estado == Pedido.CONFIRMADO,
        "puede_despachar": R.tiene_rol(request.user, R.REGISTRAR_DESPACHO) and pedido.estado != Pedido.DESPACHADO,
        "puede_trazar": R.tiene_rol(request.user, R.VER_TRAZABILIDAD),
    })


@R.rol_requerido(R.EDITAR_PEDIDOS)
def capacidad(request):
    hoy = timezone.localdate()
    dias = [hoy + timedelta(days=i) for i in range(14)]
    ocupacion = {(c.pista_id, c.fecha): c for c in Corrida.objects.exclude(estado=Corrida.ANULADA)
                 .filter(fecha__gte=hoy, fecha__lt=hoy + timedelta(days=14)).select_related("producto")}
    filas = [{"pista": p, "celdas": [ocupacion.get((p.pk, d)) for d in dias]} for p in Pista.objects.all()]
    form = ConsultaCapacidadForm(request.POST or None)
    resultado = None
    if request.method == "POST" and form.is_valid():
        try:
            resultado = servicios.promesa_entrega([{
                "producto": form.cleaned_data["producto"], "longitud": form.cleaned_data["longitud"],
                "cantidad": form.cleaned_data["cantidad"]}])
        except ValueError as exc:
            messages.error(request, str(exc))
    return render(request, "pedidos/capacidad.html", {
        "dias": dias, "filas": filas, "form": form, "resultado": resultado,
        "stock": inv.resumen_pt(solo_viguetas=True), "pendientes": len(prod.demanda_pendiente()),
    })


@R.rol_requerido(R.REGISTRAR_DESPACHO + [R.GERENCIA])
def despachos(request):
    pedidos = Pedido.objects.exclude(estado=Pedido.DESPACHADO).select_related("cliente").prefetch_related("lineas__producto")
    filas = []
    for p in pedidos:
        lineas = list(p.lineas.all())
        listas = sum(min(l.pendiente_despachar, inv.saldo_pt(l.producto, l.longitud_m)) for l in lineas)
        filas.append({"pedido": p, "pendiente": sum(l.pendiente_despachar for l in lineas), "en_patio": listas})
    filas.sort(key=lambda f: (f["pedido"].fecha_comprometida or f["pedido"].fecha_solicitada))
    return render(request, "pedidos/despachos.html", {"filas": filas,
                                                      "puede_despachar": R.tiene_rol(request.user, R.REGISTRAR_DESPACHO)})


@R.rol_requerido(R.REGISTRAR_DESPACHO)
def despachar(request, pk):
    pedido = get_object_or_404(Pedido, pk=pk)
    lineas = list(pedido.lineas.select_related("producto"))
    for l in lineas:
        l.en_patio = inv.saldo_pt(l.producto, l.longitud_m)
    if request.method == "POST":
        cantidades = {l.pk: request.POST.get(f"l_{l.pk}") or 0 for l in lineas}
        try:
            texto = request.POST.get("fecha")
            try:
                fecha = timezone.datetime.fromisoformat(texto).date() if texto else None
            except ValueError:
                raise ValueError(f"La fecha de despacho «{texto}» no es válida.") from None
            d = servicios.registrar_despacho(pedido, cantidades, request.user, fecha, request.POST.get("guia", ""))
            pedido.refresh_from_db()
            aviso = " El pedido salió ATRASADO respecto de la fecha comprometida." if pedido.atrasado else ""
            messages.success(request, f"Despacho registrado ({d.lineas.count()} líneas).{aviso}")
            return redirect("pedidos:detalle", pk=pk)
        except (ValueError, inv.SaldoInsuficiente) as exc:
            messages.error(request, str(exc))
    return render(request, "pedidos/despachar.html", {"pedido": pedido, "lineas": lineas, "hoy": timezone.localdate()})
