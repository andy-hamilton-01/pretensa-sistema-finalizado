"""
Promesa de entrega (ATP) y despacho.

Promesa de entrega
------------------
- Vigueta con saldo disponible (saldo − reservado) de esa longitud: se atiende
  de stock en el plazo comercial (24 h).
- Si no hay saldo (o es premoldeado): se estiman las corridas necesarias
  (posiciones por hilera × longitud ÷ longitud útil) y se buscan las primeras
  ventanas libres de pista + máquina, después de reservar la capacidad de los
  pedidos ya comprometidos y aún no programados. La fecha es la de la última
  corrida necesaria más un día (curado, destensado y corte).
"""
import math
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.catalogo.models import param
from apps.inventario import servicios as inv
from apps.optimizacion import secuenciacion
from apps.produccion import servicios as prod

from .models import Despacho, DespachoLinea, Pedido


def _corridas_necesarias(producto, items):
    """items: [(longitud, piezas)] → número de corridas estimado para el producto."""
    from apps.catalogo.models import Pista

    pistas = prod.pistas_de_familia(producto.familia)
    if not pistas:
        raise ValueError(f"No hay pistas habilitadas para la familia {producto.familia.codigo}.")
    L = float(Pista.objects.get(numero=pistas[0]).longitud_m)
    util = L - float(producto.familia.minimo_tecnico_m) - float(param("muestra-laboratorio-m"))
    kerf = float(param("ancho-corte-m"))
    ml_hilera = sum(math.ceil(n / producto.hileras) * (float(l) + kerf) for l, n in items)
    return max(1, math.ceil(ml_hilera / util)), pistas


def _reservar(estado, maquina, pistas, desde, cantidad):
    ventanas = secuenciacion.ventanas_libres(maquina, pistas, estado, desde, cantidad)
    for dia, pista in ventanas:
        estado.ocupadas.add((pista, dia))
        estado.uso_maquina[(maquina, dia)] = estado.uso_maquina.get((maquina, dia), 0) + 1
    return ventanas


def promesa_entrega(lineas, fecha_confirmacion=None, excluir_pedido=None):
    """Calcula la fecha comprometida de un conjunto de líneas.

    lineas: lista de dicts {producto, longitud, cantidad}. Devuelve
    {"fecha": date, "detalle": [...], "stock": {indice: bool}}.
    """
    hoy = fecha_confirmacion or timezone.localdate()
    desde = hoy + timedelta(days=1)  # el vaciado más temprano es al día siguiente
    estado = prod.estado_planta(desde)

    # 1) Capacidad ya comprometida por otros pedidos confirmados sin programar (en orden EDD)
    otros = defaultdict(list)
    for l in prod.demanda_pendiente():
        if excluir_pedido and l.pedido_id == excluir_pedido:
            continue
        otros[(l.pedido.fecha_comprometida or l.pedido.fecha_solicitada, l.pedido_id, l.producto)].append(
            (l.longitud_m, l.pendiente_programar))
    for (_, _, producto), items in sorted(otros.items(), key=lambda x: (x[0][0], x[0][1])):
        n, pistas = _corridas_necesarias(producto, items)
        try:
            _reservar(estado, producto.maquina.tipo, pistas, desde, n)
        except ValueError:
            pass

    # 2) Las líneas del pedido nuevo
    detalle, stock, fechas = [], {}, []
    pendientes = defaultdict(list)
    plazo_vigueta = int(param("plazo-comercial-vigueta-d"))
    usado_stock = defaultdict(int)
    for i, l in enumerate(lineas):
        producto, longitud, cantidad = l["producto"], Decimal(str(l["longitud"])), int(l["cantidad"])
        if producto.familia.es_vigueta:
            disponible = inv.saldo_pt(producto, longitud) - inv.reservado_pt(producto, longitud, l.get("pk")) \
                - usado_stock[(producto.pk, longitud)]
            if disponible >= cantidad:
                usado_stock[(producto.pk, longitud)] += cantidad
                stock[i] = True
                fecha = hoy + timedelta(days=plazo_vigueta)
                fechas.append(fecha)
                detalle.append({"linea": i, "texto": f"{producto.codigo} {longitud} m × {cantidad}: de stock "
                                f"(disponible {disponible})", "fecha": fecha})
                continue
        stock[i] = False
        pendientes[producto].append((i, longitud, cantidad))
    for producto, items in pendientes.items():
        n, pistas = _corridas_necesarias(producto, [(lo, c) for _, lo, c in items])
        ventanas = _reservar(estado, producto.maquina.tipo, pistas, desde, n)
        fecha = ventanas[-1][0] + timedelta(days=1)
        fechas.append(fecha)
        for i, lo, c in items:
            detalle.append({"linea": i, "texto": f"{producto.codigo} {lo} m × {c}: {n} corrida(s); "
                            f"primera ventana {ventanas[0][0]:%d/%m} pista {ventanas[0][1]}", "fecha": fecha})
    return {"fecha": max(fechas) if fechas else desde, "detalle": sorted(detalle, key=lambda d: d["linea"]), "stock": stock}


@transaction.atomic
def comprometer(pedido):
    """Aplica la promesa de entrega a un pedido guardado."""
    lineas = list(pedido.lineas.select_related("producto__familia__maquina", "producto__molde"))
    datos = [{"producto": l.producto, "longitud": l.longitud_m, "cantidad": l.cantidad, "pk": l.pk} for l in lineas]
    for l in lineas:  # la promesa se recalcula desde cero para este pedido
        if l.atender_de_stock:
            l.atender_de_stock = False
            l.save(update_fields=["atender_de_stock"])
    res = promesa_entrega(datos, pedido.fecha_confirmacion, excluir_pedido=pedido.pk)
    for i, l in enumerate(lineas):
        l.atender_de_stock = res["stock"].get(i, False)
        l.save(update_fields=["atender_de_stock"])
    pedido.fecha_comprometida = res["fecha"]
    pedido.save(update_fields=["fecha_comprometida"])
    pedido.actualizar_estado()
    return res


@transaction.atomic
def registrar_despacho(pedido, cantidades, usuario=None, fecha=None, guia=""):
    """cantidades: {linea_id: piezas}. Descuenta el producto terminado del patio."""
    from apps.catalogo.models import entero_no_negativo

    cantidades = {k: entero_no_negativo(v, "La cantidad a despachar") for k, v in cantidades.items()}
    cantidades = {k: v for k, v in cantidades.items() if v > 0}
    if not cantidades:
        raise ValueError("Indique al menos una cantidad a despachar.")
    fecha = fecha or timezone.localdate()
    if fecha > timezone.localdate():
        raise ValueError("La fecha de despacho no puede ser futura: registre lo que ya salió de la planta.")
    if fecha < pedido.fecha_confirmacion:
        raise ValueError(f"La fecha de despacho no puede ser anterior a la confirmación del pedido "
                         f"({pedido.fecha_confirmacion:%d/%m/%Y}).")
    despacho = Despacho.objects.create(pedido=pedido, fecha=fecha, guia=guia, registrado_por=usuario)
    for linea in pedido.lineas.select_related("producto"):
        cant = cantidades.get(linea.pk, 0)
        if not cant:
            continue
        if cant > linea.pendiente_despachar:
            raise ValueError(f"Se intenta despachar {cant} piezas de {linea.producto.codigo} {linea.longitud_m} m "
                             f"y solo quedan {linea.pendiente_despachar} pendientes.")
        inv.salida_pt(linea.producto, linea.longitud_m, cant, despacho=despacho, usuario=usuario)
        DespachoLinea.objects.create(despacho=despacho, linea=linea, cantidad=cant)
    pedido.actualizar_estado()
    return despacho


def indicadores_cumplimiento(qs=None):
    """% de pedidos despachados a tiempo (fecha comprometida y solicitada) y atraso medio."""
    qs = qs if qs is not None else Pedido.objects.all()
    despachados = [p for p in qs.filter(estado=Pedido.DESPACHADO).prefetch_related("despachos")]
    n = len(despachados)
    a_tiempo_c = sum(1 for p in despachados if p.cumplio_comprometida)
    a_tiempo_s = sum(1 for p in despachados if p.cumplio_solicitada)
    atrasos = [p.dias_atraso() for p in despachados]
    abiertos = [p for p in qs.exclude(estado=Pedido.DESPACHADO)]
    return {
        "despachados": n,
        "pct_comprometida": round(100 * a_tiempo_c / n, 1) if n else None,
        "pct_solicitada": round(100 * a_tiempo_s / n, 1) if n else None,
        "atraso_medio": round(sum(atrasos) / n, 2) if n else None,
        "abiertos": len(abiertos),
        "abiertos_atrasados": sum(1 for p in abiertos if p.atrasado),
    }
