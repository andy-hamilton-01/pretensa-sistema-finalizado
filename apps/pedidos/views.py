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
from .forms import CambioFechaForm, ConsultaCapacidadForm, LineasFormSet, PedidoForm
from .models import CambioFecha, Pedido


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
                                                excluir_pedido=pedido.pk,
                                                fecha_solicitada=form.cleaned_data["fecha_solicitada"])
        except ValueError as exc:
            messages.error(request, str(exc))
        if promesa and "guardar" in request.POST:
            elegida = request.POST.get("fecha_comprometida") or ""
            with transaction.atomic():
                anterior = Pedido.objects.get(pk=pedido.pk).fecha_comprometida if pedido.pk else None
                pedido = form.save(commit=False)
                if not pedido.pk:
                    pedido.creado_por = request.user
                pedido.save()
                formset.instance = pedido
                formset.save()
                res = servicios.comprometer(pedido, request.user)
                if elegida:
                    fecha = timezone.datetime.fromisoformat(elegida).date()
                    if fecha < res["fecha"]:
                        messages.warning(request, f"La fecha {fecha:%d/%m/%Y} no respeta la capacidad; se comprometió "
                                                  f"la fecha factible {res['fecha']:%d/%m/%Y}.")
                    else:
                        pedido.fecha_comprometida = fecha
                        pedido.save(update_fields=["fecha_comprometida"])
                if anterior and anterior != pedido.fecha_comprometida:
                    CambioFecha.objects.create(pedido=pedido, fecha_anterior=anterior, fecha_nueva=pedido.fecha_comprometida,
                                               motivo=CambioFecha.SOLICITUD_CLIENTE, detalle="Edición del pedido",
                                               usuario=request.user)
            if res.get("aviso"):
                messages.warning(request, res["aviso"])
            messages.success(request, f"Pedido {pedido.codigo} registrado. Fecha comprometida: "
                                      f"{pedido.fecha_comprometida:%d/%m/%Y}.")
            return redirect("pedidos:detalle", pk=pedido.pk)
    return render(request, "pedidos/form.html", {"form": form, "formset": formset, "promesa": promesa, "pedido": pedido})


@R.rol_requerido(R.VER_PEDIDOS)
def detalle(request, pk):
    pedido = get_object_or_404(Pedido.objects.select_related("cliente", "creado_por"), pk=pk)
    lineas = pedido.lineas.select_related("producto")
    corridas = Corrida.objects.filter(piezas__linea_pedido__pedido=pedido).distinct().select_related("pista", "producto")
    editor = R.tiene_rol(request.user, R.EDITAR_PEDIDOS)
    cambio_form = CambioFechaForm(request.POST if "cambiar_fecha" in request.POST else None)
    if request.method == "POST" and editor:
        try:
            if "reservar" in request.POST:
                servicios.reservar(pedido, request.user, request.POST.get("ubicacion", "").strip())
                messages.success(request, f"Pedido reservado: piezas apartadas en {pedido.ubicacion_reserva or 'el patio'}.")
                return redirect("pedidos:detalle", pk=pk)
            if "cambiar_fecha" in request.POST:
                if cambio_form.is_valid():
                    d = cambio_form.cleaned_data
                    servicios.cambiar_fecha(pedido, d["fecha_nueva"], d["motivo"], d["detalle"], request.user)
                    messages.success(request, f"Fecha comprometida cambiada al {d['fecha_nueva']:%d/%m/%Y}. "
                                              "Avise al cliente.")
                    return redirect("pedidos:detalle", pk=pk)
                messages.error(request, "Revise el cambio de fecha: " + "; ".join(
                    e for lista in cambio_form.errors.values() for e in lista))
        except ValueError as exc:
            messages.error(request, str(exc))
    sugerida = None
    if editor and pedido.estado in (Pedido.CONFIRMADO, Pedido.PROGRAMADO):
        try:
            datos = [{"producto": l.producto, "longitud": l.longitud_m, "cantidad": l.cantidad, "pk": l.pk} for l in lineas]
            sugerida = servicios.promesa_entrega(datos, timezone.localdate(), excluir_pedido=pedido.pk)["fecha"]
        except ValueError:
            sugerida = None
    return render(request, "pedidos/detalle.html", {
        "pedido": pedido, "lineas": lineas, "corridas": corridas, "despachos": pedido.despachos.prefetch_related("lineas__linea__producto"),
        "historial": pedido.historial.select_related("usuario"), "cambios": pedido.cambios_fecha.select_related("usuario"),
        "alertas": servicios.alertas_pedidos(pedido=pedido), "cambio_form": cambio_form, "sugerida": sugerida,
        "estados": Pedido.ESTADOS, "alcanzados": set(pedido.historial.values_list("estado", flat=True)) | {pedido.estado},
        "puede_editar": editor and pedido.estado == Pedido.CONFIRMADO,
        "puede_cambiar_fecha": editor and pedido.estado != Pedido.DESPACHADO,
        "puede_reservar": editor and pedido.estado == Pedido.EN_PATIO,
        "ubicaciones": servicios.ubicaciones_de(pedido) if pedido.estado == Pedido.EN_PATIO else "",
        "puede_despachar": R.tiene_rol(request.user, R.REGISTRAR_DESPACHO) and pedido.estado == Pedido.RESERVADO,
        "puede_trazar": R.tiene_rol(request.user, R.VER_TRAZABILIDAD),
    })


@R.rol_requerido(R.EDITAR_PEDIDOS + [R.CONSULTA])
def alertas(request):
    """Alertas de riesgo del día para el área comercial (apartado 5.2.1.5 c)."""
    lista_alertas = servicios.alertas_pedidos()
    return render(request, "pedidos/alertas.html", {
        "alertas": lista_alertas, "hoy": timezone.localdate(),
        "cambios": CambioFecha.objects.select_related("pedido", "usuario")[:30],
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
    pedidos = Pedido.objects.filter(estado__in=[Pedido.RESERVADO, Pedido.EN_PATIO]).select_related("cliente") \
        .prefetch_related("lineas__producto")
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
    if pedido.estado != Pedido.RESERVADO:
        messages.warning(request, f"Solo se despacha un pedido Reservado; este está {pedido.get_estado_display()}.")
        return redirect("pedidos:detalle", pk=pk)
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
