"""
Reglas de negocio del inventario. Todas las operaciones son atómicas y
ningún saldo puede quedar negativo salvo mediante un ajuste explícito.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.catalogo.models import Insumo, param
from apps.optimizacion import inventarios as calc

from .models import (
    ExistenciaProductoTerminado,
    LoteMateriaPrima,
    MovimientoInventario,
    MovimientoProductoTerminado,
    OrdenCompra,
    saldo_insumo,
)


class SaldoInsuficiente(Exception):
    """Se intenta sacar más de lo que hay."""


def momento(fecha=None, hora=8):
    """Fecha → instante con zona horaria (hoy: ahora; otro día: a la hora indicada)."""
    from datetime import datetime, time

    if fecha is None or fecha == timezone.localdate():
        return timezone.now()
    return timezone.make_aware(datetime.combine(fecha, time(hora)))


def _siguiente_codigo_lote(insumo, fecha):
    base = f"{insumo.codigo}-{fecha:%y%m%d}"
    n = LoteMateriaPrima.objects.filter(codigo__startswith=base).count() + 1
    return f"{base}-{n:02d}"


# ---------------------------------------------------------------------------
# Materia prima
# ---------------------------------------------------------------------------

@transaction.atomic
def registrar_ingreso(insumo, cantidad, usuario=None, proveedor=None, guia="", fecha=None,
                      orden_compra=None, codigo_lote=None):
    cantidad = Decimal(str(cantidad))
    if cantidad <= 0:
        raise ValueError("La cantidad debe ser positiva.")
    fecha = fecha or timezone.localdate()
    lote = LoteMateriaPrima.objects.create(
        codigo=codigo_lote or _siguiente_codigo_lote(insumo, fecha), insumo=insumo, proveedor=proveedor,
        orden_compra=orden_compra, guia=guia, fecha_ingreso=fecha, cantidad=cantidad, saldo=cantidad,
    )
    MovimientoInventario.objects.create(
        insumo=insumo, lote=lote, tipo=MovimientoInventario.INGRESO, cantidad=cantidad,
        saldo_resultante=saldo_insumo(insumo), usuario=usuario, fecha=momento(fecha),
        observacion=f"Guía {guia}" if guia else "",
    )
    if orden_compra and orden_compra.estado != OrdenCompra.RECIBIDA:
        orden_compra.estado = OrdenCompra.RECIBIDA
        orden_compra.fecha_recepcion = fecha
        orden_compra.save()
    return lote


@transaction.atomic
def consumir(insumo, cantidad, corrida=None, usuario=None, fecha=None):
    """Descuenta por FIFO de los lotes con saldo. Devuelve los movimientos creados."""
    cantidad = Decimal(str(cantidad)).quantize(Decimal("0.001"))
    if cantidad <= 0:
        return []
    lotes = list(LoteMateriaPrima.objects.select_for_update().filter(insumo=insumo, saldo__gt=0).order_by("fecha_ingreso", "id"))
    disponible = sum((l.saldo for l in lotes), Decimal("0"))
    if disponible < cantidad:
        raise SaldoInsuficiente(
            f"Saldo insuficiente de {insumo.nombre}: hay {disponible:.2f} {insumo.unidad} y se necesitan "
            f"{cantidad:.2f}. Registre el ingreso o un ajuste por conteo."
        )
    movimientos, resto = [], cantidad
    for lote in lotes:
        if resto <= 0:
            break
        toma = min(lote.saldo, resto)
        lote.saldo -= toma
        lote.save(update_fields=["saldo"])
        resto -= toma
        movimientos.append(MovimientoInventario.objects.create(
            insumo=insumo, lote=lote, tipo=MovimientoInventario.CONSUMO, cantidad=-toma,
            saldo_resultante=saldo_insumo(insumo), corrida=corrida, usuario=usuario,
            fecha=fecha or timezone.now(),
            observacion=f"Corrida {corrida.codigo}" if corrida else "",
        ))
    return movimientos


@transaction.atomic
def ajustar_por_conteo(insumo, saldo_fisico, usuario=None, observacion=""):
    """Iguala el saldo del sistema al conteo físico (única vía para corregir saldos)."""
    saldo_fisico = Decimal(str(saldo_fisico))
    if saldo_fisico < 0:
        raise ValueError("El conteo físico no puede ser negativo.")
    diferencia = saldo_fisico - saldo_insumo(insumo)
    if diferencia == 0:
        return None
    if diferencia > 0:
        lote = LoteMateriaPrima.objects.create(
            codigo=_siguiente_codigo_lote(insumo, timezone.localdate()) + "-AJ", insumo=insumo,
            cantidad=diferencia, saldo=diferencia, guia="Ajuste por conteo",
        )
        return MovimientoInventario.objects.create(
            insumo=insumo, lote=lote, tipo=MovimientoInventario.AJUSTE, cantidad=diferencia,
            saldo_resultante=saldo_insumo(insumo), usuario=usuario, observacion=observacion or "Conteo físico",
        )
    resto = -diferencia
    ultimo = None
    for lote in LoteMateriaPrima.objects.select_for_update().filter(insumo=insumo, saldo__gt=0).order_by("fecha_ingreso", "id"):
        toma = min(lote.saldo, resto)
        lote.saldo -= toma
        lote.save(update_fields=["saldo"])
        resto -= toma
        ultimo = MovimientoInventario.objects.create(
            insumo=insumo, lote=lote, tipo=MovimientoInventario.AJUSTE, cantidad=-toma,
            saldo_resultante=saldo_insumo(insumo), usuario=usuario, observacion=observacion or "Conteo físico",
        )
        if resto <= 0:
            break
    return ultimo


def consumos_diarios(insumo, dias=90, hasta=None):
    """Serie de consumo diario (incluye los días sin consumo) para d̄ y σd.

    Solo cuenta días completos: hasta ayer. Antes se incluía el día en curso, que a
    media jornada aparece con poco o ningún consumo y bajaba d̄ e inflaba σd (BUG-10).
    """
    hasta = hasta or (timezone.localdate() - timedelta(days=1))
    desde = hasta - timedelta(days=dias - 1)
    por_dia = defaultdict(Decimal)
    qs = insumo.movimientos.filter(tipo=MovimientoInventario.CONSUMO, fecha__date__gte=desde, fecha__date__lte=hasta)
    for m in qs.only("fecha", "cantidad"):
        por_dia[timezone.localtime(m.fecha).date()] += -m.cantidad
    if not por_dia:
        return []
    primero = min(por_dia)  # no se cuentan días antes del primer consumo registrado
    n = (hasta - primero).days + 1
    return [float(por_dia.get(primero + timedelta(days=i), 0)) for i in range(n)]


def plazo_tres_puntos(insumo):
    """(L, σL, origen). Con al menos «ordenes-minimas-plazo» órdenes recibidas se usa el plazo real
    (en días hábiles); si no, la estimación por tres puntos de la gerencia."""
    from apps.catalogo.calendario import habiles_entre

    plazos = [habiles_entre(oc.fecha_pedido, oc.fecha_recepcion)
              for oc in insumo.ordenes.filter(estado=OrdenCompra.RECIBIDA) if oc.fecha_recepcion]
    if plazos and len(plazos) >= int(param("ordenes-minimas-plazo")):
        from statistics import mean, pstdev

        return mean(plazos), (pstdev(plazos) if len(plazos) > 1 else 0.0), f"{len(plazos)} órdenes registradas"
    L, sL = calc.plazo_tres_puntos(insumo.plazo_min_d, insumo.plazo_probable_d, insumo.plazo_max_d)
    return L, sL, "tres puntos (gerencia)"


def demanda_anual(insumo):
    """Consumo de los últimos 365 días si está registrado; si no, el estimado de 2025 (Tabla 5.11)."""
    hace_un_anio = timezone.now() - timedelta(days=365)
    registrado = -(insumo.movimientos.filter(tipo=MovimientoInventario.CONSUMO, fecha__gte=hace_un_anio)
                   .aggregate(t=Sum("cantidad"))["t"] or 0)
    return (Decimal(registrado), "registrado (365 días)") if registrado else (insumo.consumo_anual_estimado, "estimado 2025")


def consumo_programado_diario(insumo, dias, desde=None):
    """Consumo diario medio que prevén las corridas programadas en los próximos ``dias`` días hábiles."""
    from apps.catalogo.calendario import sumar_habiles
    from apps.produccion.models import Corrida
    from apps.produccion.servicios import consumo_de_corrida

    desde = desde or timezone.localdate()
    hasta = sumar_habiles(desde, max(1, dias) - 1)
    total = Decimal("0")
    for c in Corrida.objects.filter(estado__in=[Corrida.PROGRAMADA, Corrida.EN_PROCESO], fecha__gte=desde,
                                    fecha__lte=hasta).select_related("producto__familia"):
        total += consumo_de_corrida(c)[0].get(insumo, Decimal("0"))
    return float(total) / max(1, dias)


def pedido_sin_recibir(insumo):
    return insumo.ordenes.filter(estado=OrdenCompra.PENDIENTE).aggregate(t=Sum("cantidad"))["t"] or Decimal("0")


def politica_insumo(insumo, hoy=None):
    """Política del Cuadro 5.2 y modelo de la clase A (Tabla 5.11) con el consumo programado.

    Clase A: revisión continua; ROP = d·L + SS con SS = 1,65·d·σL; lote económico (o el que fija la gerencia,
    limitado por el almacén). Clase B: revisión continua con el umbral de la gerencia. Clase C: revisión
    semanal con el umbral de la gerencia."""
    import math

    hoy = hoy or timezone.localdate()
    L, sL, origen_L = plazo_tres_puntos(insumo)
    anual, origen_D = demanda_anual(insumo)
    dias_habiles = int(param("dias-habiles-anio"))
    horizonte = max(1, math.ceil(L))
    programado = consumo_programado_diario(insumo, horizonte, hoy)
    if programado > 0:
        d, origen_d = programado, f"consumo programado de los próximos {horizonte} días hábiles"
    else:
        d, origen_d = float(anual) / dias_habiles, f"demanda media anual / {dias_habiles} días hábiles (sin corridas programadas)"
    saldo = float(saldo_insumo(insumo))
    en_camino = float(pedido_sin_recibir(insumo))
    clase = insumo.clase_abc or "C"
    datos = {"insumo": insumo, "clase": clase, "L": L, "sigma_L": sL, "origen_L": origen_L, "d": d, "origen_d": origen_d,
             "demanda_anual": float(anual), "origen_D": origen_D, "saldo": saldo, "en_camino": en_camino,
             "posicion": saldo + en_camino, "cobertura_dias": saldo / d if d else None,
             "umbral": float(insumo.umbral_gerencia) if insumo.umbral_gerencia is not None else None,
             "ROP": None, "SS": None, "lote": None, "EOQ": None, "maximo": None, "excede_almacen": False}
    datos["cobertura_alerta"] = datos["cobertura_dias"] is not None and datos["cobertura_dias"] < L
    if clase == "A" and insumo.precio_unitario:
        m = calc.modelo_clase_a(
            anual, dias_habiles, insumo.precio_unitario, insumo.plazo_min_d, insumo.plazo_probable_d, insumo.plazo_max_d,
            costo_pedir=float(param("costo-pedir-bs")), tasa_mantener=float(param("tasa-mantener-anual")),
            capacidad_almacen=insumo.capacidad_almacen, lote_fijado=insumo.lote_adoptado, demanda_diaria=d)
        if origen_L != "tres puntos (gerencia)":  # plazo real de las órdenes registradas
            m["L"], m["sigma_L"] = L, sL
            m["SS"] = calc.stock_seguridad_plazo(d, sL)
            m["ROP"] = d * L + m["SS"]
            m["maximo"] = m["SS"] + m["lote"]
            m["excede_almacen"] = bool(insumo.capacidad_almacen and m["maximo"] > float(insumo.capacidad_almacen))
        datos.update({k: m[k] for k in ("ROP", "SS", "lote", "EOQ", "maximo", "excede_almacen", "origen_lote",
                                         "pedidos_anio", "H")})
        datos["revision"] = "Continua, con cada ingreso y consumo; conteo físico mensual"
        datos["regla"] = "Punto de reorden y lote calculados"
        datos["alerta"] = datos["posicion"] <= datos["ROP"]
    elif clase == "B":
        datos["revision"] = "Continua, con cada ingreso y consumo; conteo mensual"
        datos["regla"] = "Umbral de la gerencia"
        datos["alerta"] = datos["umbral"] is not None and datos["posicion"] <= datos["umbral"]
    else:
        datos["revision"] = "Semanal"
        datos["regla"] = "Umbral mínimo fijado por la gerencia"
        datos["alerta"] = datos["umbral"] is not None and datos["posicion"] <= datos["umbral"]
    return datos


def punto_reorden_insumo(insumo):
    plazos = [oc.plazo_dias for oc in insumo.ordenes.filter(estado=OrdenCompra.RECIBIDA) if oc.plazo_dias is not None]
    datos = calc.punto_reorden(
        consumos_diarios(insumo, int(param("dias-demanda-rop"))), plazos,
        plazo_defecto=float(insumo.plazo_reposicion_dias), nivel_servicio=float(param("nivel-servicio")),
    )
    datos["saldo"] = float(saldo_insumo(insumo))
    datos["alerta"] = datos["dias_observados"] > 0 and datos["saldo"] <= datos["ROP"]
    datos["cobertura_dias"] = datos["saldo"] / datos["d_media"] if datos["d_media"] else None
    return datos


def clasificar_abc(guardar=True):
    """ABC por valor anual. Usa el consumo registrado de los últimos 365 días si existe;
    si no, el consumo anual estimado de 2025 (Tabla 4.5 del proyecto)."""
    hace_un_anio = timezone.now() - timedelta(days=365)
    items, origen = [], {}
    for ins in Insumo.objects.all():
        registrado = -(ins.movimientos.filter(tipo=MovimientoInventario.CONSUMO, fecha__gte=hace_un_anio)
                       .aggregate(t=Sum("cantidad"))["t"] or 0)
        consumo = Decimal(registrado) if registrado else ins.consumo_anual_estimado
        origen[ins.codigo] = ("registrado (365 días)" if registrado else "estimado 2025", consumo)
        valor = consumo * ins.precio_unitario if ins.precio_unitario else None
        items.append((ins.codigo, valor))
    filas = calc.clasificacion_abc(items, float(param("abc-limite-a")), float(param("abc-limite-b")))
    insumos = {i.codigo: i for i in Insumo.objects.all()}
    for f in filas:
        ins = insumos[f["clave"]]
        f["insumo"] = ins
        f["origen"], f["consumo"] = origen[f["clave"]]
        if guardar and ins.clase_abc != f["clase"]:
            ins.clase_abc = f["clase"]
            ins.save(update_fields=["clase_abc"])
    return filas


# ---------------------------------------------------------------------------
# Producto terminado
# ---------------------------------------------------------------------------

@transaction.atomic
def entrada_pt(producto, longitud, cantidad, ubicacion, corrida=None, usuario=None, observacion="", fecha=None):
    if cantidad <= 0:
        return None
    ex, _ = ExistenciaProductoTerminado.objects.select_for_update().get_or_create(
        producto=producto, longitud_m=Decimal(str(longitud)), ubicacion=ubicacion)
    ex.cantidad += int(cantidad)
    ex.save(update_fields=["cantidad"])
    return MovimientoProductoTerminado.objects.create(
        producto=producto, longitud_m=ex.longitud_m, ubicacion=ubicacion, tipo=MovimientoProductoTerminado.ENTRADA,
        cantidad=int(cantidad), saldo_resultante=saldo_pt(producto, ex.longitud_m), corrida=corrida, usuario=usuario,
        observacion=observacion, fecha=fecha or timezone.now(),
    )


def saldo_pt(producto, longitud):
    return ExistenciaProductoTerminado.objects.filter(
        producto=producto, longitud_m=Decimal(str(longitud))).aggregate(t=Sum("cantidad"))["t"] or 0


@transaction.atomic
def salida_pt(producto, longitud, cantidad, despacho=None, usuario=None):
    """Saca piezas del patio empezando por la ubicación con más saldo."""
    longitud = Decimal(str(longitud))
    disponible = saldo_pt(producto, longitud)
    if disponible < cantidad:
        raise SaldoInsuficiente(
            f"No hay suficiente {producto.codigo} de {longitud} m en el patio: hay {disponible} y se piden {cantidad}."
        )
    resto, movimientos = int(cantidad), []
    for ex in ExistenciaProductoTerminado.objects.select_for_update().filter(
            producto=producto, longitud_m=longitud, cantidad__gt=0).order_by("-cantidad"):
        toma = min(ex.cantidad, resto)
        ex.cantidad -= toma
        ex.save(update_fields=["cantidad"])
        resto -= toma
        movimientos.append(MovimientoProductoTerminado.objects.create(
            producto=producto, longitud_m=longitud, ubicacion=ex.ubicacion, tipo=MovimientoProductoTerminado.SALIDA,
            cantidad=-toma, saldo_resultante=saldo_pt(producto, longitud), despacho=despacho, usuario=usuario,
        ))
        if resto == 0:
            break
    return movimientos


@transaction.atomic
def ajustar_pt(producto, longitud, ubicacion, conteo, usuario=None):
    if conteo < 0:
        raise ValueError("El conteo no puede ser negativo.")
    ex, _ = ExistenciaProductoTerminado.objects.select_for_update().get_or_create(
        producto=producto, longitud_m=Decimal(str(longitud)), ubicacion=ubicacion)
    diferencia = int(conteo) - ex.cantidad
    if diferencia == 0:
        return None
    ex.cantidad = int(conteo)
    ex.save(update_fields=["cantidad"])
    return MovimientoProductoTerminado.objects.create(
        producto=producto, longitud_m=ex.longitud_m, ubicacion=ubicacion, tipo=MovimientoProductoTerminado.AJUSTE,
        cantidad=diferencia, saldo_resultante=saldo_pt(producto, ex.longitud_m), usuario=usuario, observacion="Conteo físico",
    )


def reservado_pt(producto, longitud, excluir_linea=None, excluir_pedido=None):
    """Piezas del patio apartadas para pedidos aún no despachados.

    - Líneas que se atienden de stock: todo lo pendiente de despachar.
    - Líneas producidas para el pedido (En patio o Reservado): lo producido y aún no despachado.
    """
    from apps.pedidos.models import LineaPedido, Pedido

    total = 0
    qs = LineaPedido.objects.filter(producto=producto, longitud_m=Decimal(str(longitud))) \
        .exclude(pedido__estado=Pedido.DESPACHADO)
    if excluir_linea is not None:
        qs = qs.exclude(pk=excluir_linea)
    if excluir_pedido is not None:
        qs = qs.exclude(pedido_id=excluir_pedido)
    for l in qs:
        if l.atender_de_stock:
            total += l.pendiente_despachar
        elif l.pedido.estado in (Pedido.EN_PATIO, Pedido.RESERVADO):
            total += min(l.pendiente_despachar, max(0, l.piezas_producidas - l.piezas_despachadas))
    return total


def stock_emergencia_de(longitud):
    return calc.stock_emergencia(
        longitud, camada=int(param("camada-piezas")),
        camadas_comercial=float(param("emergencia-camadas-comercial")),
        camadas_mayor=float(param("emergencia-camadas-mayor")),
        rango_min=float(param("rango-comercial-min-m")), rango_max=float(param("rango-comercial-max-m")),
    )


def resumen_pt(solo_viguetas=False, con_rop=True):
    """Saldo por producto × longitud con disponible, reservado y alerta.

    La alerta de la vigueta compara el disponible con el punto de reorden por longitud (SS de 20.100 ml
    repartido según las ventas + demanda de dos días hábiles, apartado 5.2.1.4 d). El stock de emergencia
    de diez camadas se muestra solo como referencia."""
    filas = defaultdict(lambda: {"saldo": 0, "ubicaciones": {}})
    qs = ExistenciaProductoTerminado.objects.select_related("producto__familia").filter(cantidad__gt=0)
    if solo_viguetas:
        qs = qs.filter(producto__familia__es_vigueta=True)
    for ex in qs:
        clave = (ex.producto, ex.longitud_m)
        filas[clave]["saldo"] += ex.cantidad
        filas[clave]["ubicaciones"][ex.ubicacion] = ex.cantidad
    rops = {}
    if con_rop:
        from apps.produccion.planificacion import punto_reorden_pt

        rops, _ = punto_reorden_pt()
        for datos in rops.values():  # longitudes con venta y sin existencia también se controlan
            filas[(datos["producto"], Decimal(str(datos["longitud"])).quantize(Decimal("0.01")))]
    resultado = []
    for (producto, longitud), d in sorted(filas.items(), key=lambda x: (x[0][0].codigo, -x[0][1])):
        emergencia = stock_emergencia_de(longitud) if producto.familia.es_vigueta else 0
        reservado = reservado_pt(producto, longitud) if d["saldo"] else 0
        r = rops.get((producto.pk, Decimal(str(longitud)).quantize(Decimal("0.01"))))
        rop = r["rop"] if r else None
        disponible = d["saldo"] - reservado
        resultado.append({
            "producto": producto, "longitud": longitud, "saldo": d["saldo"], "reservado": reservado,
            "disponible": disponible, "ubicaciones": d["ubicaciones"], "emergencia": emergencia,
            "rop": rop, "ss_piezas": r["ss_piezas"] if r else None, "participacion": r["participacion"] if r else None,
            "alerta": rop is not None and disponible <= rop,
            "camadas": round(d["saldo"] / int(param("camada-piezas")), 1) if producto.familia.es_vigueta else None,
        })
    return resultado
