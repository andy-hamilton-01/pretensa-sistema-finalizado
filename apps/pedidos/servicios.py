"""
Seguimiento de pedidos (Capítulo V, apartado 5.2.1.5): fecha comprometida,
ciclo de estados, reserva, despacho, cambios de fecha y alertas de riesgo.

Regla de la fecha comprometida
------------------------------
1. Vigueta con existencia de todas las longitudes en el patio: el día hábil
   siguiente a la confirmación; el pedido pasa de Confirmado a Reservado.
2. Vigueta sin existencia de alguna longitud: el día hábil siguiente al corte
   de la próxima corrida programada del mismo tipo (o de la primera ventana
   libre de la viguetera si no hay ninguna programada).
3. Premoldeado: el primer día en que el programa tiene libres a la vez una
   pista y la extrusora y la materia prima está cubierta, más un día hábil de
   curado, ensayo y corte y dos días hábiles de margen (parámetros editables).
4. Si la fecha resultante es posterior a la solicitada, se avisa al área
   comercial para que la informe al cliente antes de aceptar.
"""
import math
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.catalogo.calendario import habil_siguiente, sumar_habiles
from apps.catalogo.models import param
from apps.inventario import servicios as inv
from apps.optimizacion import secuenciacion
from apps.produccion import servicios as prod

from .models import CambioFecha, Despacho, DespachoLinea, HistorialEstado, Pedido

AVISO_FECHA = "Informe la fecha al cliente antes de aceptar"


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
    ventanas = secuenciacion.ventanas_libres(maquina, pistas, estado, desde, cantidad,
                                             limite_planta=prod.limite_planta)
    for dia, pista in ventanas:
        estado.ocupadas.add((pista, dia))
        estado.uso_maquina[(maquina, dia)] = estado.uso_maquina.get((maquina, dia), 0) + 1
    return ventanas


def _vigueta_sin_stock(estado, producto, items, hoy, desde):
    """Regla 2: corte de la próxima corrida programada del mismo tipo + 1 día hábil."""
    from apps.produccion.models import Corrida

    corte_d = int(param("curado-corte-d"))
    proxima = Corrida.objects.filter(producto=producto, estado__in=[Corrida.PROGRAMADA, Corrida.EN_PROCESO],
                                     fecha__gte=hoy).order_by("fecha", "orden").first()
    if proxima:
        vaciado, origen = proxima.fecha, f"corrida programada {proxima.codigo} ({proxima.fecha:%d/%m}, pista {proxima.pista.numero})"
    else:
        n, pistas = _corridas_necesarias(producto, items)
        ventanas = _reservar(estado, producto.maquina.tipo, pistas, desde, n)
        vaciado, origen = ventanas[-1][0], f"sin corrida programada: primera ventana libre de la viguetera " \
                                         f"{ventanas[0][0]:%d/%m} pista {ventanas[0][1]}"
    corte = sumar_habiles(vaciado, corte_d)
    return habil_siguiente(corte), f"{origen}; corte {corte:%d/%m}"


def _premoldeado(estado, producto, items, desde):
    """Regla 3: pista y extrusora libres con materia prima cubierta + curado/corte + margen."""
    n, pistas = _corridas_necesarias(producto, items)
    requerimiento = prod.consumo_estimado(producto, n)
    inicio, notas = desde, []
    for _ in range(12):  # cada vuelta salta a la próxima entrega de un insumo no cubierto
        prueba = secuenciacion.Estado(ultima_maquina_pista=dict(estado.ultima_maquina_pista),
                                      ultimo_molde=estado.ultimo_molde, ocupadas=set(estado.ocupadas),
                                      uso_maquina=dict(estado.uso_maquina), capacidad=estado.capacidad)
        ventanas = secuenciacion.ventanas_libres(producto.maquina.tipo, pistas, prueba, inicio, n,
                                                 limite_planta=prod.limite_planta)
        faltan = prod.faltante_materia_prima(ventanas[0][0], requerimiento)
        if not faltan:
            break
        siguientes = []
        for insumo in faltan:
            fecha, hay_orden = prod.proxima_entrega(insumo, ventanas[0][0])
            siguientes.append(fecha)
            notas.append(f"{insumo.nombre} no cubierto el {ventanas[0][0]:%d/%m}: se espera la entrega del "
                         f"{fecha:%d/%m}" + ("" if hay_orden else " (no hay orden de compra: pídalo hoy)"))
            if not hay_orden:
                requerimiento.pop(insumo)  # se supone que la orden sugerida llegará en el plazo medio
        inicio = max(siguientes)
    ventanas = _reservar(estado, producto.maquina.tipo, pistas, inicio, n)
    vaciado = ventanas[-1][0]
    fecha = sumar_habiles(vaciado, int(param("curado-corte-d")) + int(param("margen-premoldeado-d")))
    texto = (f"{n} corrida(s); pista {ventanas[0][1]} y extrusora libres el {ventanas[0][0]:%d/%m}; último vaciado "
             f"{vaciado:%d/%m} + {param('curado-corte-d'):.0f} día hábil de curado y corte + "
             f"{param('margen-premoldeado-d'):.0f} de margen")
    return fecha, texto, notas


def promesa_entrega(lineas, fecha_confirmacion=None, excluir_pedido=None, fecha_solicitada=None):
    """Calcula la fecha comprometida de un conjunto de líneas con la regla del Capítulo V.

    lineas: lista de dicts {producto, longitud, cantidad}. Devuelve
    {"fecha", "detalle", "stock": {indice: bool}, "regla", "aviso", "todo_stock"}.
    """
    hoy = fecha_confirmacion or timezone.localdate()
    desde = hoy + timedelta(days=1)  # el vaciado más temprano es al día siguiente
    estado = prod.estado_planta(desde)

    # Capacidad ya comprometida por otros pedidos confirmados sin programar (en orden de fecha)
    otros = defaultdict(list)
    for l in prod.demanda_pendiente():
        if excluir_pedido and l.pedido_id == excluir_pedido:
            continue
        otros[(l.pedido.fecha_comprometida or l.pedido.fecha_solicitada, l.pedido_id, l.producto)].append(
            (l.longitud_m, l.pendiente_programar))
    for (_, _, producto), items in sorted(otros.items(), key=lambda x: (x[0][0], x[0][1])):
        if producto.familia.es_vigueta:
            continue  # la vigueta se programa en las corridas del programa maestro
        n, pistas = _corridas_necesarias(producto, items)
        try:
            _reservar(estado, producto.maquina.tipo, pistas, desde, n)
        except ValueError:
            pass

    detalle, stock, fechas, reglas, notas = [], {}, [], set(), []
    pendientes = defaultdict(list)
    usado_stock = defaultdict(int)
    plazo_vigueta = int(param("plazo-comercial-vigueta-d"))
    for i, l in enumerate(lineas):
        producto, longitud, cantidad = l["producto"], Decimal(str(l["longitud"])), int(l["cantidad"])
        if producto.familia.es_vigueta:
            disponible = inv.saldo_pt(producto, longitud) - inv.reservado_pt(
                producto, longitud, l.get("pk"), excluir_pedido=excluir_pedido) - usado_stock[(producto.pk, longitud)]
            if disponible >= cantidad:
                usado_stock[(producto.pk, longitud)] += cantidad
                stock[i] = True
                fecha = sumar_habiles(hoy, plazo_vigueta) if plazo_vigueta else hoy
                fechas.append(fecha)
                reglas.add(1)
                detalle.append({"linea": i, "texto": f"{producto.codigo} {longitud} m × {cantidad}: de existencia "
                                f"(disponible {disponible}); día hábil siguiente", "fecha": fecha})
                continue
        stock[i] = False
        pendientes[producto].append((i, longitud, cantidad))
    for producto, items in pendientes.items():
        lc = [(lo, c) for _, lo, c in items]
        if producto.familia.es_vigueta:
            fecha, texto = _vigueta_sin_stock(estado, producto, lc, hoy, desde)
            reglas.add(2)
        else:
            fecha, texto, extra = _premoldeado(estado, producto, lc, desde)
            notas += extra
            reglas.add(3)
        fechas.append(fecha)
        for i, lo, c in items:
            detalle.append({"linea": i, "texto": f"{producto.codigo} {lo} m × {c}: {texto}", "fecha": fecha})
    fecha = max(fechas) if fechas else habil_siguiente(hoy)
    aviso = ""
    if fecha_solicitada and fecha > fecha_solicitada:
        aviso = (f"{AVISO_FECHA}: la fecha calculada ({fecha:%d/%m/%Y}) es posterior a la que solicita el cliente "
                 f"({fecha_solicitada:%d/%m/%Y}).")
    return {"fecha": fecha, "detalle": sorted(detalle, key=lambda d: d["linea"]), "stock": stock,
            "regla": sorted(reglas), "aviso": aviso, "notas": notas,
            "todo_stock": bool(lineas) and all(stock.get(i) for i in range(len(lineas)))}


@transaction.atomic
def comprometer(pedido, usuario=None):
    """Aplica la promesa de entrega a un pedido guardado. Si es vigueta con existencia de todas
    sus longitudes, el pedido pasa directamente a Reservado."""
    lineas = list(pedido.lineas.select_related("producto__familia__maquina", "producto__molde"))
    datos = [{"producto": l.producto, "longitud": l.longitud_m, "cantidad": l.cantidad, "pk": l.pk} for l in lineas]
    for l in lineas:  # la promesa se recalcula desde cero para este pedido
        if l.atender_de_stock:
            l.atender_de_stock = False
            l.save(update_fields=["atender_de_stock"])
    res = promesa_entrega(datos, pedido.fecha_confirmacion, excluir_pedido=pedido.pk,
                          fecha_solicitada=pedido.fecha_solicitada)
    for i, l in enumerate(lineas):
        l.atender_de_stock = res["stock"].get(i, False)
        l.save(update_fields=["atender_de_stock"])
    pedido.fecha_comprometida = res["fecha"]
    pedido.save(update_fields=["fecha_comprometida"])
    if not pedido.historial.exists():
        HistorialEstado.objects.create(pedido=pedido, estado=Pedido.CONFIRMADO, usuario=usuario or pedido.creado_por)
    if res["todo_stock"]:
        reservar(pedido, usuario or pedido.creado_por)
    else:
        pedido.actualizar_estado(usuario=usuario)
    return res


def ubicaciones_de(pedido):
    from apps.inventario.models import ExistenciaProductoTerminado

    ubic = set()
    for l in pedido.lineas.all():
        ubic |= set(ExistenciaProductoTerminado.objects.filter(producto=l.producto, longitud_m=l.longitud_m,
                                                                cantidad__gt=0).values_list("ubicacion", flat=True))
    return ", ".join(sorted(ubic))


@transaction.atomic
def reservar(pedido, usuario=None, ubicacion=""):
    """El área comercial aparta piezas y ubicación para el pedido (estado Reservado).

    Procede si todas las líneas se atienden de existencia o si el pedido está En patio, y si el
    patio tiene las piezas pendientes sin tocar las apartadas para otros pedidos."""
    pedido.refresh_from_db()
    lineas = list(pedido.lineas.select_related("producto__familia"))
    todo_stock = lineas and all(l.atender_de_stock for l in lineas)
    if pedido.estado == Pedido.RESERVADO:
        raise ValueError("El pedido ya está reservado.")
    if pedido.estado not in (Pedido.EN_PATIO,) and not (todo_stock and pedido.estado == Pedido.CONFIRMADO):
        raise ValueError(f"Solo se reserva un pedido En patio o de vigueta con existencia; está {pedido.get_estado_display()}.")
    necesidad = defaultdict(int)
    for l in lineas:
        necesidad[(l.producto, l.longitud_m)] += l.pendiente_despachar
    for (producto, longitud), n in necesidad.items():
        libre = inv.saldo_pt(producto, longitud) - inv.reservado_pt(producto, longitud, excluir_pedido=pedido.pk)
        if libre < n:
            raise ValueError(f"En el patio hay {max(libre, 0)} piezas libres de {producto.codigo} {longitud} m "
                             f"y el pedido necesita {n}.")
    pedido.reservado_en = timezone.now()
    pedido.reservado_por = usuario
    pedido.ubicacion_reserva = (ubicacion or ubicaciones_de(pedido))[:40]
    pedido.save(update_fields=["reservado_en", "reservado_por", "ubicacion_reserva"])
    pedido.actualizar_estado(usuario=usuario)
    return pedido


@transaction.atomic
def cambiar_fecha(pedido, nueva, motivo, detalle="", usuario=None):
    """Registra un cambio de la fecha comprometida con su motivo (lista cerrada)."""
    motivos = dict(CambioFecha.MOTIVOS)
    if motivo not in motivos:
        raise ValueError("Indique el motivo del cambio de fecha (lista cerrada).")
    detalle = (detalle or "").strip()
    if motivo == CambioFecha.OTRO and not detalle:
        raise ValueError("Con el motivo «Otro» debe describir la causa del cambio.")
    if nueva is None:
        raise ValueError("Indique la nueva fecha comprometida.")
    if pedido.estado == Pedido.DESPACHADO:
        raise ValueError("El pedido ya fue despachado.")
    if nueva == pedido.fecha_comprometida:
        raise ValueError("La nueva fecha es igual a la comprometida.")
    if nueva < pedido.fecha_confirmacion:
        raise ValueError("La nueva fecha no puede ser anterior a la confirmación del pedido.")
    cambio = CambioFecha.objects.create(pedido=pedido, fecha_anterior=pedido.fecha_comprometida, fecha_nueva=nueva,
                                        motivo=motivo, detalle=detalle[:200], usuario=usuario)
    pedido.fecha_comprometida = nueva
    pedido.save(update_fields=["fecha_comprometida"])
    return cambio


@transaction.atomic
def registrar_despacho(pedido, cantidades, usuario=None, fecha=None, guia=""):
    """cantidades: {linea_id: piezas}. Descuenta el producto terminado del patio."""
    from apps.catalogo.models import entero_no_negativo

    cantidades = {k: entero_no_negativo(v, "La cantidad a despachar") for k, v in cantidades.items()}
    cantidades = {k: v for k, v in cantidades.items() if v > 0}
    if not cantidades:
        raise ValueError("Indique al menos una cantidad a despachar.")
    if pedido.estado != Pedido.RESERVADO:
        raise ValueError(f"Solo se despacha un pedido Reservado (piezas y ubicación apartadas); este está "
                         f"{pedido.get_estado_display()}.")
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
    pedido.actualizar_estado(usuario=usuario)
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


def _pct(n, d):
    return round(100 * n / d, 1) if d else None


def indicadores_pedidos(qs=None):
    """Indicadores de la Tabla 5.13: cumplimiento por familia y pedidos con fecha comprometida."""
    qs = qs if qs is not None else Pedido.objects.all()
    pedidos = list(qs.prefetch_related("lineas__producto__familia", "despachos"))
    vig = [p for p in pedidos if p.estado == Pedido.DESPACHADO and not p.es_premoldeado]
    pre = [p for p in pedidos if p.estado == Pedido.DESPACHADO and p.es_premoldeado]
    return {
        "vigueta_despachados": len(vig),
        "vigueta_en_plazo": _pct(sum(1 for p in vig if p.cumplio_comprometida), len(vig)),
        "premoldeado_despachados": len(pre),
        "premoldeado_en_fecha": _pct(sum(1 for p in pre if p.cumplio_comprometida), len(pre)),
        "pedidos": len(pedidos),
        "con_fecha": _pct(sum(1 for p in pedidos if p.fecha_comprometida), len(pedidos)),
    }


# ---------------------------------------------------------------------------
# Alertas de riesgo (apartado 5.2.1.5 c): se calculan cada día para el área comercial
# ---------------------------------------------------------------------------
ALERTA_MP, ALERTA_CORRIDA, ALERTA_ENSAYO = "mp", "corrida", "ensayo"


def alertas_pedidos(hoy=None, pedido=None):
    """Pedidos programados en riesgo: materia prima no cubierta, corrida no iniciada en fecha o ensayo
    de transferencia que no alcanza la resistencia para destensar."""
    from apps.produccion.models import Corrida

    hoy = hoy or timezone.localdate()
    qs = Pedido.objects.filter(estado__in=[Pedido.PROGRAMADO, Pedido.EN_PRODUCCION, Pedido.EN_PATIO])
    if pedido is not None:
        qs = qs.filter(pk=pedido.pk)
    alertas, cache_mp = [], {}
    for p in qs.order_by("fecha_comprometida", "codigo"):
        for c in p.corridas.select_related("producto__familia", "pista").order_by("fecha"):
            if c.estado == Corrida.PROGRAMADA:
                if c.fecha < hoy:
                    alertas.append({"pedido": p, "tipo": ALERTA_CORRIDA, "corrida": c,
                                    "texto": f"La corrida {c.codigo} (pista {c.pista.numero}) debía iniciarse el "
                                             f"{c.fecha:%d/%m/%Y} y no se inició."})
                consumo, _ = prod.consumo_de_corrida(c)
                for insumo in consumo:
                    clave = (insumo.pk, c.fecha)
                    if clave not in cache_mp:
                        cache_mp[clave] = prod.saldo_proyectado(insumo, c.fecha)
                    if cache_mp[clave] < 0:
                        alertas.append({"pedido": p, "tipo": ALERTA_MP, "corrida": c,
                                        "texto": f"El requerimiento de {insumo.nombre} de la corrida {c.codigo} "
                                                 f"({c.fecha:%d/%m}) no está cubierto: faltan "
                                                 f"{-cache_mp[clave]:,.0f} {insumo.unidad}."})
            e = c.ensayo_transferencia
            if e is not None and e.conforme is False:
                alertas.append({"pedido": p, "tipo": ALERTA_ENSAYO, "corrida": c,
                                "texto": f"El ensayo de transferencia de la corrida {c.codigo} dio {e.resistencia_mpa} "
                                         f"MPa, por debajo de los {e.minimo_norma} MPa para destensar."})
    return alertas
