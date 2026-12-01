"""
Plan maestro de producción (Capítulo V, apartado 5.2.1.1): pronóstico de la
vigueta con señal de rastreo, programa maestro con la capacidad vigente y
requerimiento bruto de materiales; y punto de reorden del producto terminado
por longitud (apartado 5.2.1.4 d).
"""
import math
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from apps.catalogo.calendario import habiles_del_mes, meses_desde
from apps.catalogo.models import CapacidadPlanta, Familia, Pista, Producto, param
from apps.optimizacion import maestro, pronostico

from .models import Corrida, VentaMensual

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


def nombre_mes(anio, mes):
    return f"{MESES[mes - 1].capitalize()} {anio}"


# ---------------------------------------------------------------------------
# Pronóstico y señal de rastreo
# ---------------------------------------------------------------------------

def ventas_base(anio=None):
    anio = anio or int(param("anio-base-pronostico"))
    ventas = {v.mes: float(v.ml) for v in VentaMensual.objects.filter(anio=anio)}
    faltan = [m for m in range(1, 13) if m not in ventas]
    if faltan:
        raise ValueError(f"Faltan las ventas de {', '.join(MESES[m - 1] for m in faltan)} de {anio} para calcular el pronóstico.")
    return anio, [ventas[m] for m in range(1, 13)]


def modelo():
    """Pronóstico por descomposición, su ajuste, la comparación con el promedio móvil de dos meses
    y el stock de seguridad de la vigueta."""
    anio, ventas = ventas_base()
    m = pronostico.descomposicion(ventas)
    ajuste = pronostico.error_ajuste(ventas, m)
    ss, pm2 = pronostico.stock_seguridad_vigueta(ventas)
    return {"anio_base": anio, "ventas": ventas, **m, "ajuste": ajuste, "pm2": pm2, "ss_calculado": ss}


def seguimiento(mod=None):
    """Meses posteriores al año base con venta registrada: error y señal de rastreo acumulada."""
    mod = mod or modelo()
    filas, errores = [], []
    for v in VentaMensual.objects.filter(anio__gt=mod["anio_base"]).order_by("anio", "mes"):
        f = mod["pronostico"][v.mes - 1]
        e = float(v.ml) - f
        errores.append(e)
        s = pronostico.senal_rastreo(mod["ajuste"]["errores"], errores)
        filas.append({"anio": v.anio, "mes": v.mes, "nombre": nombre_mes(v.anio, v.mes), "real": float(v.ml),
                      "pronostico": f, "error": e, **s, "origen": v.get_origen_display()})
    actual = filas[-1] if filas else {**pronostico.senal_rastreo(mod["ajuste"]["errores"], []), "nombre": None}
    return {"filas": filas, "actual": actual, "alerta": bool(filas) and actual["fuera"],
            "limite": pronostico.LIMITE_SENAL}


def venta_del_mes_desde_despachos(anio, mes):
    """Metros de vigueta despachados en el mes (para registrar la venta mensual desde el sistema)."""
    from apps.inventario.models import MovimientoProductoTerminado

    total = Decimal("0")
    for m in MovimientoProductoTerminado.objects.filter(
            tipo=MovimientoProductoTerminado.SALIDA, producto__familia__es_vigueta=True,
            fecha__year=anio, fecha__month=mes).only("cantidad", "longitud_m"):
        total += -m.cantidad * m.longitud_m
    return total


# ---------------------------------------------------------------------------
# Programa maestro y requerimiento de materiales
# ---------------------------------------------------------------------------

def stock_vigueta_ml():
    from apps.inventario.models import ExistenciaProductoTerminado

    return sum((e.cantidad * e.longitud_m for e in ExistenciaProductoTerminado.objects.filter(
        producto__familia__es_vigueta=True, cantidad__gt=0)), Decimal("0"))


def _premoldeado_programado(anio, mes):
    vistos = set()
    for c in Corrida.objects.filter(fecha__year=anio, fecha__month=mes, producto__familia__es_vigueta=False) \
            .exclude(estado=Corrida.ANULADA):
        vistos.add(c.grupo_combinado or c.pk)
    return len(vistos)


def programa_maestro(desde=None, meses=None, cap_planta=None, constituir_ss=False):
    """Filas de la Tabla 5.3 para el horizonte indicado.

    cap_planta: escenario de corridas por día de toda la planta (None: el de la capacidad vigente).
    constituir_ss: suma al primer mes en curso la diferencia entre el stock de seguridad y la existencia."""
    mod = modelo()
    desde = desde or (mod["anio_base"] + 1, 1)
    meses = meses or int(param("horizonte-pronostico-meses"))
    reserva = int(param("corridas-premoldeado-mes"))
    pistas = Pista.objects.count() or 7
    hoy = timezone.localdate()
    ajuste_ss = float(param("ss-vigueta-ml")) - float(stock_vigueta_ml()) if constituir_ss else 0.0
    entrada = []
    for anio, mes in meses_desde(desde[0], desde[1], meses):
        cap = CapacidadPlanta.vigente(date(anio, mes, 1))
        programadas = _premoldeado_programado(anio, mes)
        ajuste = ajuste_ss if constituir_ss and (anio, mes) == (hoy.year, hoy.month) else 0.0
        entrada.append({
            "anio": anio, "mes": mes, "nombre": nombre_mes(anio, mes), "dias": habiles_del_mes(anio, mes),
            "pronostico": mod["pronostico"][mes - 1], "ajuste": ajuste,
            "premoldeado": max(reserva, programadas), "premoldeado_pedidos": programadas,
            "cap_viguetera": cap.corridas_dia_viguetera if cap else 3, "cap_extrusora": cap.corridas_dia_extrusora if cap else 3,
            "pistas": pistas, "cap_planta": cap_planta if cap_planta is not None else (cap.corridas_dia_planta if cap else None),
        })
    filas = maestro.programa_maestro(entrada, float(param("ml-por-corrida-vigueta")))
    dosif, acero = _dosificacion_vigueta()
    for f in filas:
        f["materiales"] = maestro.explosion(f["corridas_vigueta"], f["produccion_ml"],
                                            float(param("m3-por-corrida-vigueta")), dosif, acero)
    tot = maestro.totales(filas)
    tot["materiales"] = maestro.explosion(tot["corridas_vigueta"], tot["produccion_ml"],
                                          float(param("m3-por-corrida-vigueta")), dosif, acero)
    return {"filas": filas, "totales": tot, "modelo": mod, "ajuste_ss": ajuste_ss, "reserva": reserva}


def _dosificacion_vigueta():
    vp = Familia.objects.filter(es_vigueta=True).first()
    dosif = {}
    if vp:
        for d in vp.dosificacion.select_related("insumo"):
            dosif[d.insumo.codigo] = float(d.cantidad_por_m3)
    acero = Producto.objects.filter(familia__es_vigueta=True).values_list("acero_kg_ml", flat=True).first()
    return dosif, float(acero or 0)


def requerimiento_premoldeados():
    """Materiales de los pedidos de premoldeado pendientes, pedido por pedido, con su dosificación."""
    from apps.pedidos.models import Pedido
    from apps.pedidos.servicios import _corridas_necesarias

    from . import servicios

    filas = []
    for p in Pedido.objects.exclude(estado=Pedido.DESPACHADO).prefetch_related("lineas__producto__familia"):
        por_producto = defaultdict(list)
        for l in p.lineas.all():
            if not l.producto.familia.es_vigueta and l.pendiente_despachar:
                por_producto[l.producto].append((l.longitud_m, l.pendiente_despachar))
        for producto, items in por_producto.items():
            try:
                n, _ = _corridas_necesarias(producto, items)
            except ValueError:
                continue
            filas.append({"pedido": p, "producto": producto, "corridas": n,
                          "consumo": {i.codigo: float(q) for i, q in servicios.consumo_estimado(producto, n).items()}})
    return filas


# ---------------------------------------------------------------------------
# Producto terminado: stock de seguridad y punto de reorden por longitud
# ---------------------------------------------------------------------------

def participacion_ventas():
    """{(producto, longitud): fracción de los metros vendidos}. Usa los despachos de los últimos 365 días;
    si aún no hay, la producción registrada (corridas cerradas) como aproximación."""
    from apps.inventario.models import MovimientoProductoTerminado
    from apps.produccion.models import PiezaCorrida

    ml = defaultdict(float)
    desde = timezone.now() - timedelta(days=365)
    for m in MovimientoProductoTerminado.objects.filter(
            tipo=MovimientoProductoTerminado.SALIDA, producto__familia__es_vigueta=True, fecha__gte=desde) \
            .select_related("producto"):
        ml[(m.producto, m.longitud_m)] += float(-m.cantidad * m.longitud_m)
    origen = "despachos de los últimos 365 días"
    if not ml:
        origen = "producción registrada (sin despachos aún)"
        for p in PiezaCorrida.objects.filter(corrida__estado=Corrida.CERRADA, corrida__producto__familia__es_vigueta=True) \
                .select_related("corrida__producto"):
            from .servicios import producto_para_longitud

            producto = producto_para_longitud(p.corrida.producto, p.longitud_m)
            ml[(producto, p.longitud_m)] += float((p.cantidad_real or 0) * p.longitud_m)
    total = sum(ml.values())
    return ({k: v / total for k, v in ml.items() if v > 0} if total else {}), origen


def punto_reorden_pt(hoy=None):
    """{(producto_id, longitud): datos}: SS de la vigueta repartido según las ventas y
    ROP = demanda de «dias-reposicion-pt» días hábiles + su parte del SS (en piezas)."""
    hoy = hoy or timezone.localdate()
    partes, origen = participacion_ventas()
    if not partes:
        return {}, origen
    try:
        mod = modelo()
        demanda_mes = mod["pronostico"][hoy.month - 1]
    except ValueError:
        demanda_mes = 0.0
    d_total = demanda_mes / max(1, habiles_del_mes(hoy.year, hoy.month))
    ss_total = float(param("ss-vigueta-ml"))
    dias = float(param("dias-reposicion-pt"))
    salida = {}
    for (producto, longitud), parte in partes.items():
        largo = float(longitud)
        ss_ml, d_ml = ss_total * parte, d_total * parte
        salida[(producto.pk, Decimal(str(longitud)).quantize(Decimal("0.01")))] = {
            "producto": producto, "longitud": longitud, "participacion": parte, "ss_ml": ss_ml, "d_ml": d_ml,
            "ss_piezas": ss_ml / largo, "rop": math.ceil((d_ml * dias + ss_ml) / largo - 1e-9),
        }
    return salida, origen
