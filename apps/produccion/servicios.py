"""
Reglas de negocio de producción: cierre de corridas (con consumo automático
de materia prima y entrada de producto terminado), estado de la planta para
programar, generación del programa y conteo de cambios.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.catalogo.models import Familia, Pista, Producto, param
from apps.inventario import servicios as inv
from apps.optimizacion import cambios as calc_cambios
from apps.optimizacion import corte, secuenciacion

from .models import Corrida, PiezaCorrida, ProgramaProduccion

Q3 = Decimal("0.001")
TOLERANCIA_M_HILERA = Decimal("0.01")


# ---------------------------------------------------------------------------
# Consumo de materia prima (lista de materiales)
# ---------------------------------------------------------------------------

def consumo_de_corrida(corrida):
    """{insumo: cantidad} que consume la corrida.

    hormigón (m³) = ml vaciados × m³ por ml del producto
    insumo i      = hormigón × consumo de i por m³ (dosificación de la familia)
    acero (kg)    = ml vaciados × kg de acero por ml
    ml vaciados   = hileras × longitud de pista (en el cierre: piezas + remanente + observado)
    """
    producto = corrida.producto
    ml = corrida.ml_vaciados if corrida.estado == Corrida.CERRADA and corrida.ml_efectivos else \
        Decimal(corrida.hileras) * corrida.longitud_pista_m
    m3 = ml * producto.m3_por_ml
    consumo = {}
    for d in producto.familia.dosificacion.select_related("insumo"):
        consumo[d.insumo] = (m3 * d.cantidad_por_m3).quantize(Q3)
    if producto.acero_kg_ml:
        from apps.catalogo.models import Insumo

        acero = Insumo.objects.filter(codigo="ACE").first()
        if acero:
            consumo[acero] = consumo.get(acero, Decimal("0")) + (ml * producto.acero_kg_ml).quantize(Q3)
    return {k: v for k, v in consumo.items() if v > 0}, m3


def consumo_estimado(producto, corridas=1):
    """Materia prima de ``corridas`` corridas completas del producto (requerimiento de materiales)."""
    pistas = pistas_de_familia(producto.familia)
    largo = Pista.objects.get(numero=pistas[0]).longitud_m if pistas else Decimal("165")
    simulada = Corrida(producto=producto, hileras=producto.hileras, longitud_pista_m=largo, estado=Corrida.PROGRAMADA)
    consumo, _ = consumo_de_corrida(simulada)
    return {i: q * corridas for i, q in consumo.items()}


def saldo_proyectado(insumo, dia):
    """Saldo de materia prima al final de ``dia``: existencia + órdenes pendientes que llegan hasta ese día
    − consumo de las corridas programadas o en proceso hasta ese día."""
    from apps.inventario.models import OrdenCompra

    llegan = sum((oc.cantidad for oc in insumo.ordenes.filter(estado=OrdenCompra.PENDIENTE)
                  if oc.entrega_esperada <= dia), Decimal("0"))
    programado = Decimal("0")
    for c in Corrida.objects.filter(estado__in=[Corrida.PROGRAMADA, Corrida.EN_PROCESO], fecha__lte=dia) \
            .select_related("producto__familia"):
        programado += consumo_de_corrida(c)[0].get(insumo, Decimal("0"))
    return inv.saldo_insumo(insumo) + llegan - programado


def faltante_materia_prima(dia, requerimiento):
    """{insumo: faltante} si el saldo proyectado al día no cubre el requerimiento adicional."""
    faltan = {}
    for insumo, cantidad in requerimiento.items():
        disponible = saldo_proyectado(insumo, dia)
        if disponible < cantidad:
            faltan[insumo] = cantidad - disponible
    return faltan


def proxima_entrega(insumo, despues_de):
    """Fecha esperada de la próxima entrega del insumo posterior a ``despues_de``.

    Si no hay órdenes pendientes, se supone que se pide hoy y llega en el plazo medio."""
    import math

    from apps.catalogo.calendario import sumar_habiles
    from apps.inventario.models import OrdenCompra

    fechas = sorted(oc.entrega_esperada for oc in insumo.ordenes.filter(estado=OrdenCompra.PENDIENTE)
                    if oc.entrega_esperada > despues_de)
    if fechas:
        return fechas[0], True
    media, _, _ = inv.plazo_tres_puntos(insumo)
    return max(sumar_habiles(timezone.localdate(), math.ceil(media)), despues_de + timedelta(days=1)), False


def producto_para_longitud(producto, longitud):
    """Las viguetas VP 1 a VP 8 son rangos de longitud de la misma sección: una pieza
    de relleno de 2,50 m cortada en una corrida de VP 2 entra al patio como VP 1."""
    if producto.admite_longitud(longitud) or not producto.familia.es_vigueta:
        return producto
    for otro in producto.familia.productos.filter(activo=True):
        if otro.admite_longitud(longitud):
            return otro
    return producto


@transaction.atomic
def iniciar_corrida(corrida, usuario=None):
    if corrida.estado != Corrida.PROGRAMADA:
        raise ValueError("Solo se puede iniciar una corrida programada.")
    corrida.estado = Corrida.EN_PROCESO
    corrida.inicio_vaciado = timezone.now()
    corrida.save()
    for p in corrida.pedidos:
        p.actualizar_estado(usuario=usuario)


@transaction.atomic
def cerrar_corrida(corrida, cantidades_reales, remanente_por_hilera, usuario=None, ubicacion="F1",
                   ml_observados=Decimal("0"), resistencia_transferencia=None):
    """Registra el resultado del corte en el punto donde ocurre.

    cantidades_reales: {pieza_id: piezas cortadas}. Descuenta la materia prima
    según la dosificación (FIFO por lote), ingresa el producto terminado al
    patio y actualiza el estado de los pedidos. Si falta materia prima, nada
    se guarda (transacción atómica).
    """
    if corrida.estado == Corrida.CERRADA:
        raise ValueError("La corrida ya está cerrada.")
    if corrida.estado == Corrida.ANULADA:
        raise ValueError("La corrida está anulada.")
    rem = Decimal(str(remanente_por_hilera))
    if rem < 0:
        raise ValueError("El remanente no puede ser negativo.")
    if resistencia_transferencia not in (None, ""):
        from .models import Ensayo

        Ensayo.objects.create(corrida=corrida, edad="24h", fecha=timezone.localdate(),
                              resistencia_mpa=Decimal(str(resistencia_transferencia)), registrado_por=usuario)
    transferencia = corrida.ensayo_transferencia
    if transferencia is not None and transferencia.conforme is False:
        raise ValueError(f"El ensayo de transferencia ({transferencia.resistencia_mpa} MPa) no alcanza los "
                         f"{transferencia.minimo_norma} MPa para destensar: no se puede cortar. Registre un nuevo ensayo.")
    piezas = list(corrida.piezas.all())
    ml = Decimal("0")
    from apps.catalogo.models import entero_no_negativo

    for p in piezas:
        p.cantidad_real = entero_no_negativo(cantidades_reales.get(p.pk, p.cantidad_plan),
                                             f"Las piezas cortadas de {p.longitud_m} m")
        p.ubicacion = p.ubicacion or ubicacion
        p.save(update_fields=["cantidad_real", "ubicacion"])
        ml += p.longitud_m * p.cantidad_real
    # BUG-06: por hilera, lo cortado + el remanente + lo observado no puede superar la pista
    # (tolerancia de 0,01 m por redondeos; criterio del Excel: (A+C+D+E)/hileras frente a «Comparativo»).
    ml_observados = Decimal(str(ml_observados))
    por_hilera = (ml + rem * corrida.hileras + ml_observados) / corrida.hileras
    if por_hilera - corrida.longitud_pista_m > TOLERANCIA_M_HILERA:
        raise ValueError(
            f"Las piezas ({ml / corrida.hileras:.2f} m por hilera) más el remanente ({rem} m) suman "
            f"{por_hilera:.2f} m por hilera y superan la pista de {corrida.longitud_pista_m} m "
            f"(tolerancia {TOLERANCIA_M_HILERA} m). Revise las cantidades cortadas o el remanente medido.")
    corrida.ml_efectivos = ml
    corrida.ml_observados = ml_observados
    corrida.remanente_por_hilera_m = rem
    corrida.remanente_total_m = rem * corrida.hileras
    corrida.estado = Corrida.CERRADA
    corrida.cerrada_por = usuario
    corrida.cerrada_en = timezone.now()
    if not corrida.fin_vaciado:
        corrida.fin_vaciado = corrida.cerrada_en
    corrida.save()

    consumo, _ = consumo_de_corrida(corrida)
    for insumo, cantidad in consumo.items():
        inv.consumir(insumo, cantidad, corrida=corrida, usuario=usuario)
    for p in piezas:
        inv.entrada_pt(producto_para_longitud(corrida.producto, p.longitud_m), p.longitud_m, p.cantidad_real, p.ubicacion,
                       corrida=corrida, usuario=usuario, observacion=f"Corrida {corrida.codigo}")
    for pedido in corrida.pedidos:
        pedido.actualizar_estado(usuario=usuario)
    return corrida


# ---------------------------------------------------------------------------
# Estado de la planta
# ---------------------------------------------------------------------------

def pistas_de_familia(familia):
    permitidas = set(Pista.objects.filter(familias=familia).values_list("numero", flat=True))
    preferidas = [int(x) for x in familia.pistas_preferidas.split(",") if x.strip().isdigit()]
    orden = [p for p in preferidas if p in permitidas] + sorted(permitidas - set(preferidas))
    return orden


def estado_planta(desde):
    """Situación previa a programar: última máquina por pista, último molde,
    pistas ocupadas y uso de máquinas desde la fecha indicada."""
    from apps.catalogo.models import CapacidadPlanta, Maquina

    capacidad = {m.tipo: m.corridas_max_dia for m in Maquina.objects.all()}
    vigente = CapacidadPlanta.vigente(desde)
    if vigente:
        capacidad.update(vigente.por_maquina())
    estado = secuenciacion.Estado(capacidad=capacidad)
    activas = Corrida.objects.exclude(estado=Corrida.ANULADA).select_related("pista", "maquina", "producto__molde", "producto__familia")
    for pista in Pista.objects.all():
        ultima = activas.filter(pista=pista, fecha__lt=desde).order_by("-fecha", "-orden", "-id").first()
        if ultima:
            estado.ultima_maquina_pista[pista.numero] = ultima.maquina.tipo
    ult_ext = activas.filter(maquina__tipo="extrusora", fecha__lt=desde).order_by("-fecha", "-orden", "-id").first()
    estado.ultimo_molde = ult_ext.producto.clave_molde if ult_ext else None
    vistos = set()
    for c in activas.filter(fecha__gte=desde):
        estado.ocupadas.add((c.pista.numero, c.fecha))
        clave = c.grupo_combinado or c.pk  # una pista combinada usa la máquina una vez
        if (clave, c.fecha) not in vistos:
            vistos.add((clave, c.fecha))
            estado.uso_maquina[(c.maquina.tipo, c.fecha)] = estado.uso_maquina.get((c.maquina.tipo, c.fecha), 0) + 1
    return estado


# ---------------------------------------------------------------------------
# Generación del programa de producción
# ---------------------------------------------------------------------------

def limite_planta(fecha):
    """Corridas por día de toda la planta vigentes en la fecha (None: sin límite de planta)."""
    from apps.catalogo.models import CapacidadPlanta

    vigente = CapacidadPlanta.vigente(fecha)
    return vigente.corridas_dia_planta if vigente else None


def demanda_pendiente():
    """Líneas de pedidos confirmados que aún no tienen corrida ni se atienden de stock."""
    from apps.pedidos.models import LineaPedido, Pedido

    lineas = LineaPedido.objects.select_related("pedido", "producto__familia", "producto__molde") \
        .exclude(pedido__estado=Pedido.DESPACHADO).filter(atender_de_stock=False)
    return [l for l in lineas if l.pendiente_programar > 0]


def generar_propuesta(desde, reponer_stock=False, relleno=False, regla_corte=True, ventana_dias=None):
    """Corta la demanda pendiente por producto y secuencia las corridas con las tres reglas.

    Paso 1 de la regla quincenal: entran los premoldeados cuya fecha comprometida cae dentro de la
    ventana (dos semanas) y la reposición de vigueta; los demás quedan para la ventana siguiente.
    regla_corte: completa cada corrida con la regla de combinación (apartado 5.2.1.3); relleno: usa en
    cambio el relleno del optimizador (herramienta de comparación).
    Devuelve un diccionario serializable (se guarda en la sesión hasta aprobar).
    """
    ventana_dias = int(ventana_dias or param("ventana-secuenciacion-d"))
    limite = desde + timedelta(days=ventana_dias - 1)
    lineas, diferidas = [], []
    for l in demanda_pendiente():
        fecha = l.pedido.fecha_comprometida or l.pedido.fecha_solicitada
        if not l.producto.familia.es_vigueta and fecha > limite:
            diferidas.append(l)
        else:
            lineas.append(l)
    siguiente = min(diferidas, key=lambda l: (l.pedido.fecha_comprometida or l.pedido.fecha_solicitada), default=None)
    siguiente_grupo = (siguiente.producto.familia.maquina.tipo, siguiente.producto.clave_molde) if siguiente else None
    por_producto = defaultdict(list)
    for l in lineas:
        por_producto[l.producto].append(l)
    if reponer_stock:
        for item in inv.resumen_pt(solo_viguetas=True):
            if item["alerta"]:
                # se repone hasta un múltiplo del punto de reorden de la longitud (parámetro editable)
                objetivo = int(item["rop"] * float(param("reposicion-objetivo-veces")))
                faltan = max(int(param("camada-piezas")), objetivo - item["disponible"])
                por_producto[item["producto"]].append(("stock", item["longitud"], faltan))

    corridas, trabajos = [], []
    cupos_ctx = {}
    ml_pista = {p.numero: p.longitud_m for p in Pista.objects.all()}
    for producto, items in por_producto.items():
        familia = producto.familia
        pistas = pistas_de_familia(familia)
        if not pistas:
            continue
        longitud = float(ml_pista[pistas[0]])
        demandas, destino = [], []
        for it in items:
            if isinstance(it, tuple):
                demandas.append(corte.Demanda(float(it[1]), it[2], "stock"))
            else:
                demandas.append(corte.Demanda(float(it.longitud_m), it.pendiente_programar, it.pedido.codigo))
                destino.append(it)
        relleno_m = longitudes_relleno(producto) if relleno and not regla_corte else None
        res = corte.resolver(demandas, longitud, producto.hileras, float(familia.minimo_tecnico_m),
                             ancho_corte_m=float(param("ancho-corte-m")), muestra_m=float(param("muestra-laboratorio-m")),
                             relleno_m=relleno_m)
        # Asignar las piezas de cada corrida a las líneas por fecha comprometida (EDD)
        pendientes = {l.pk: l.pendiente_programar for l in destino}
        destino.sort(key=lambda l: (l.pedido.fecha_comprometida or l.pedido.fecha_solicitada, l.pedido.codigo))
        for c in res.corridas:
            filas, fechas = [], []
            for fila in c.filas():
                total = fila["total"]
                ph = fila["por_hilera"]  # se anota solo en la primera parte; las demás repiten la misma fila del patrón
                if fila["origen"] == "pedido":
                    for l in destino:
                        if total <= 0:
                            break
                        if float(l.longitud_m) == fila["longitud"] and pendientes[l.pk] > 0:
                            toma = min(total, pendientes[l.pk])
                            pendientes[l.pk] -= toma
                            total -= toma
                            filas.append({"longitud": fila["longitud"], "por_hilera": ph, "cantidad": toma,
                                          "linea": l.pk, "pedido": l.pedido.codigo, "relleno": False})
                            ph = 0
                            fechas.append(l.pedido.fecha_comprometida or l.pedido.fecha_solicitada)
                if total > 0:
                    filas.append({"longitud": fila["longitud"], "por_hilera": ph, "cantidad": total,
                                  "linea": None, "pedido": "stock", "relleno": fila["origen"] != "pedido"})
            regla_info = None
            if regla_corte:
                filas, regla_info = aplicar_regla(producto, longitud, filas, cupos_ctx)
            compromiso = min(fechas) if fechas else desde + timedelta(days=30)
            idx = len(corridas)
            ocupacion = round(100 * sum(f["longitud"] * f["por_hilera"] for f in c.filas()) / longitud, 1)  # % de la hilera con piezas
            corridas.append({
                "idx": idx, "producto": producto.pk, "producto_codigo": producto.codigo, "hileras": producto.hileras,
                "ocupacion": ocupacion, "baja_ocupacion": ocupacion < float(param("ocupacion-minima-pct")),
                "maquina": familia.maquina.tipo, "molde": producto.clave_molde, "filas": filas,
                "remanente_hilera": regla_info["remanente_despues"] if regla_info else c.remanente_por_hilera_m,
                "evitable": c.evitable_total_m, "regla": regla_info,
                "compromiso": compromiso.isoformat(), "metodo": res.metodo,
            })
            trabajos.append(secuenciacion.Trabajo(
                id=idx, maquina=familia.maquina.tipo, molde=producto.clave_molde, fecha_compromiso=compromiso,
                pistas=pistas, etiqueta=f"{producto.codigo} #{idx + 1}",
            ))
    if not trabajos:
        return None
    estado = estado_planta(desde)
    comp = secuenciacion.comparar_reglas(trabajos, estado, desde, float(param("cambio-maquina-h")), float(param("cambio-molde-h")),
                                         siguiente_grupo=siguiente_grupo)
    excepciones = comp.pop("excepciones")
    reglas = {}
    for regla, (asig, resumen) in comp.items():
        reglas[regla] = {
            "resumen": resumen,
            "asignaciones": [{"idx": a.trabajo.id, "fecha": a.fecha.isoformat(), "pista": a.pista,
                              "cambio_maquina": a.cambio_maquina, "cambio_molde": a.cambio_molde,
                              "atraso": a.atraso_dias} for a in asig],
        }
    return {"desde": desde.isoformat(), "corridas": corridas, "reglas": reglas, "ventana_dias": ventana_dias,
            "hasta": limite.isoformat(), "diferidas": sorted({l.pedido.codigo for l in diferidas}),
            "siguiente_grupo": list(siguiente_grupo) if siguiente_grupo else None,
            "excepciones": [{"idx": t.id, "motivo": m, "pedidos": sorted({f["pedido"] for f in corridas[t.id]["filas"]
                                                                          if f["pedido"] != "stock"})}
                            for t, m in excepciones if m.startswith("Fecha comprometida")],
            "regla_corte": regla_corte}


# ---------------------------------------------------------------------------
# Regla de combinación de longitudes (apartado 5.2.1.3)
# ---------------------------------------------------------------------------

def produccion_por_longitud(anio, solo_vigueta=True):
    """{longitud (m, Decimal): piezas producidas en el año} en corridas cerradas."""
    qs = PiezaCorrida.objects.filter(corrida__estado=Corrida.CERRADA, corrida__fecha__year=anio)
    if solo_vigueta:
        qs = qs.filter(corrida__producto__familia__es_vigueta=True)
    salida = defaultdict(int)
    for longitud, n in qs.values_list("longitud_m", "cantidad_real"):
        salida[longitud] += n or 0
    return dict(salida)


def alta_rotacion(anio=None):
    """Longitudes de vigueta con más de «unidades-alta-rotacion» piezas producidas en el año base."""
    anio = anio or int(param("anio-base-pronostico"))
    umbral = int(param("unidades-alta-rotacion"))
    return sorted(float(l) for l, n in produccion_por_longitud(anio).items() if n > umbral)


def cupos_regla(anio_actual=None, anio_base=None):
    """{longitud (m): piezas que la regla aún puede cambiar este año} = tope × producción del año base − ya cambiado."""
    anio_actual = anio_actual or timezone.localdate().year
    anio_base = anio_base or int(param("anio-base-pronostico"))
    tope = float(param("tope-ajuste-longitud-pct")) / 100
    usado = defaultdict(int)
    for longitud, a in PiezaCorrida.objects.filter(corrida__fecha__year=anio_actual).exclude(ajuste_regla=0) \
            .exclude(corrida__estado=Corrida.ANULADA).values_list("longitud_m", "ajuste_regla"):
        usado[float(longitud)] += abs(a)
    return {float(l): max(0, int(tope * n) - usado[float(l)]) for l, n in produccion_por_longitud(anio_base).items()}


def aplicar_regla(producto, longitud_pista, filas, ctx):
    """Aplica la regla a las filas de una corrida propuesta y devuelve (filas, resumen)."""
    from apps.optimizacion import regla_corte

    familia = producto.familia
    if "alta" not in ctx:
        ctx["alta"] = alta_rotacion()
        ctx["cupos"] = cupos_regla()
    patron = defaultdict(int)
    for f in filas:
        patron[f["longitud"]] += f["por_hilera"]
    stock = {f["longitud"] for f in filas if f["linea"] is None}
    if familia.es_vigueta:
        vp = Producto.objects.filter(familia=familia, activo=True)
        mins = [p.longitud_min_m for p in vp if p.longitud_min_m]
        maxs = [p.longitud_max_m for p in vp if p.longitud_max_m]
        rango = (float(min(mins)), float(max(maxs))) if mins and maxs else None
        r = regla_corte.ajuste_por_regla(patron, longitud_pista, familia.minimo_tecnico_m, producto.hileras, True,
                                         ctx["alta"], ctx["cupos"], modificables=stock, rango=rango,
                                         ancho_corte_m=float(param("ancho-corte-regla-m")))
    else:
        estandar = [float(i["longitud"]) for i in inv.resumen_pt() if i["producto"] == producto and i["alerta"]]
        r = regla_corte.ajuste_por_regla(patron, longitud_pista, familia.minimo_tecnico_m, producto.hileras, False,
                                         estandar=estandar, ancho_corte_m=float(param("ancho-corte-regla-m")))
    if not r.ajustada:
        return filas, {"texto": r.ajustes[0].texto(), "motivo": r.motivo, "recuperado": 0.0,
                       "remanente_antes": r.remanente_antes_m, "remanente_despues": r.remanente_antes_m}
    nuevas = [dict(f) for f in filas]
    for longitud_mm, delta in r.cambios_por_longitud().items():
        longitud = longitud_mm / 1000
        ctx["cupos"][longitud] = ctx["cupos"].get(longitud, 0) - abs(delta)
        por_hilera = delta // producto.hileras
        if delta < 0:  # se alarga: sale de una fila de stock de esa longitud
            fila = next(f for f in nuevas if f["linea"] is None and abs(f["longitud"] - longitud) < 1e-9 and f["cantidad"] > 0)
            fila["cantidad"] += delta
            fila["por_hilera"] = max(0, fila["por_hilera"] + por_hilera)
            fila["ajuste"] = fila.get("ajuste", 0) + delta
        else:
            nuevas.append({"longitud": longitud, "por_hilera": por_hilera, "cantidad": delta, "linea": None,
                           "pedido": "stock", "relleno": True, "ajuste": delta})
    nuevas = [f for f in nuevas if f["cantidad"] > 0]
    return nuevas, {"texto": "; ".join(a.texto() for a in r.ajustes), "motivo": "", "recuperado": r.recuperado_m,
                    "remanente_antes": r.remanente_antes_m, "remanente_despues": r.remanente_despues_m}


def simular_regla(anio, muestra=None):
    """Aplica la regla a las corridas cerradas del año (Tabla 5.9) con el tope anual por longitud.

    muestra: códigos de corrida a considerar (p. ej. la muestra de 211 del diagnóstico); None = todas."""
    from apps.optimizacion import regla_corte

    alta = alta_rotacion(anio)
    kerf = float(param("ancho-corte-regla-m"))
    tope = float(param("tope-ajuste-longitud-pct")) / 100
    cupos = {float(l): int(tope * n) for l, n in produccion_por_longitud(anio).items()}
    familias = defaultdict(lambda: {"corridas": 0, "evitable": 0.0, "recuperado": 0.0, "ajustadas": 0})
    detalle = []
    qs = Corrida.objects.filter(estado=Corrida.CERRADA, fecha__year=anio).exclude(remanente_por_hilera_m=None) \
        .select_related("producto__familia").prefetch_related("piezas").order_by("fecha", "orden")
    if muestra is not None:
        qs = qs.filter(codigo__in=muestra)
    estandar_fam = defaultdict(set)  # medidas con demanda registrada: las producidas del mismo producto en el mes
    for c in qs:
        if not c.producto.familia.es_vigueta:
            estandar_fam[(c.producto_id, c.fecha.month)] |= {float(p.longitud_m) for p in c.piezas.all()}
    for c in qs:
        fam = c.producto.familia
        patron = defaultdict(int)
        for p in c.piezas.all():  # piezas por hilera: lo registrado entre las hileras (redondeado: piezas observadas)
            n = round((p.cantidad_real or 0) / c.hileras) if c.hileras else 0
            if n:
                patron[float(p.longitud_m)] += n
        completo = bool(patron)
        evitable = float(c.remanente_evitable_m or 0)
        f = familias[fam.codigo]
        f["corridas"] += 1
        f["evitable"] += evitable
        if not completo or evitable <= 0:
            continue
        efectiva = sum(l * n for l, n in patron.items()) + float(c.remanente_por_hilera_m)
        if fam.es_vigueta:
            r = regla_corte.ajuste_por_regla(patron, efectiva, fam.minimo_tecnico_m, c.hileras, True, alta, cupos,
                                             ancho_corte_m=kerf)
        else:
            r = regla_corte.ajuste_por_regla(patron, efectiva, fam.minimo_tecnico_m, c.hileras, False,
                                             estandar=estandar_fam[(c.producto_id, c.fecha.month)], ancho_corte_m=kerf)
        if r.ajustada:
            for l_mm, delta in r.cambios_por_longitud().items():
                cupos[l_mm / 1000] = cupos.get(l_mm / 1000, 0) - abs(delta)
            recuperado = min(evitable, r.recuperado_m)
            f["recuperado"] += recuperado
            f["ajustadas"] += 1
            detalle.append({"corrida": c, "texto": "; ".join(a.texto() for a in r.ajustes), "recuperado": recuperado,
                            "antes": r.remanente_antes_m, "despues": r.remanente_despues_m})
    filas = []
    for codigo in sorted(familias, key=lambda k: -familias[k]["corridas"]):
        d = familias[codigo]
        filas.append({"familia": codigo, **d, "pct": 100 * d["recuperado"] / d["evitable"] if d["evitable"] else None})
    tot = {k: sum(f[k] for f in filas) for k in ("corridas", "evitable", "recuperado", "ajustadas")}
    tot["pct"] = 100 * tot["recuperado"] / tot["evitable"] if tot["evitable"] else None
    return {"filas": filas, "total": tot, "detalle": detalle, "alta_rotacion": alta}


def longitudes_relleno(producto):
    """Longitudes con que se rellena el sobrante de una corrida.

    Vigueta: primero las longitudes de vigueta que están en stock de emergencia;
    si no hay, las longitudes de stock del rango de VP 1 (2,50 a 4,00 m cada
    0,50 m), como hace hoy la planta. Premoldeados: sin relleno (bajo pedido).
    """
    if not producto.familia.es_vigueta:
        return None
    criticas = [float(i["longitud"]) for i in inv.resumen_pt(solo_viguetas=True) if i["alerta"]]
    return criticas or [2.5, 3.0, 3.5, 4.0]


@transaction.atomic
def guardar_programa(propuesta, regla, usuario=None, nombre=None):
    from apps.pedidos.models import LineaPedido

    desde = timezone.datetime.fromisoformat(propuesta["desde"]).date()
    asignaciones = {a["idx"]: a for a in propuesta["reglas"][regla]["asignaciones"]}
    fechas = [timezone.datetime.fromisoformat(a["fecha"]).date() for a in asignaciones.values()]
    programa = ProgramaProduccion.objects.create(
        nombre=nombre or f"Programa desde {desde:%d/%m/%Y}", fecha_inicio=desde, fecha_fin=max(fechas),
        regla=regla, resumen={k: v["resumen"] for k, v in propuesta["reglas"].items()}, creado_por=usuario,
    )
    pistas = {p.numero: p for p in Pista.objects.all()}
    pedidos = set()
    creadas = {}
    for c in propuesta["corridas"]:
        a = asignaciones[c["idx"]]
        producto = Producto.objects.select_related("familia__maquina", "molde").get(pk=c["producto"])
        fecha = timezone.datetime.fromisoformat(a["fecha"]).date()
        orden = Corrida.objects.filter(fecha=fecha).count() + 1
        corrida = Corrida.objects.create(
            codigo=f"C{fecha:%y%m%d}-{a['pista']}", programa=programa, fecha=fecha, orden=orden,
            pista=pistas[a["pista"]], producto=producto, maquina=producto.familia.maquina, molde=producto.molde,
            hileras=producto.hileras, longitud_pista_m=pistas[a["pista"]].longitud_m,
            remanente_esperado_m=Decimal(str(c["remanente_hilera"])),
        )
        creadas[c["idx"]] = corrida
        for f in c["filas"]:
            linea = LineaPedido.objects.get(pk=f["linea"]) if f["linea"] else None
            PiezaCorrida.objects.create(
                corrida=corrida, longitud_m=Decimal(str(f["longitud"])), piezas_por_hilera=f["por_hilera"],
                cantidad_plan=f["cantidad"], linea_pedido=linea, es_relleno=f["relleno"], ajuste_regla=f.get("ajuste", 0),
            )
            if linea:
                pedidos.add(linea.pedido)
    if regla == "quincenal":
        from .models import ExcepcionSecuencia

        for e in propuesta.get("excepciones", []):
            ExcepcionSecuencia.objects.create(programa=programa, corrida=creadas.get(e["idx"]), pedidos=", ".join(e["pedidos"])[:120],
                                              motivo=e["motivo"][:250], registrado_por=usuario)
    for p in pedidos:
        p.actualizar_estado(usuario=usuario)
    return programa


@transaction.atomic
def aprobar_programa(programa, usuario, hoy=None):
    """Paso 6 de la regla: el programa se comunica a la cuadrilla con al menos un día de anticipación."""
    hoy = hoy or timezone.localdate()
    primera = programa.corridas.order_by("fecha").values_list("fecha", flat=True).first() or programa.fecha_inicio
    if primera <= hoy:
        raise ValueError(f"El programa empieza el {primera:%d/%m/%Y}: debe aprobarse al menos un día antes para que la "
                         "cuadrilla conozca cada cambio antes de que ocurra.")
    programa.estado = ProgramaProduccion.APROBADO
    programa.aprobado_por = usuario
    programa.aprobado_en = timezone.now()
    programa.save()


# ---------------------------------------------------------------------------
# Cambios de máquina y de molde sobre los datos del sistema
# ---------------------------------------------------------------------------

def registros_para_cambios(qs=None):
    qs = qs if qs is not None else Corrida.objects.exclude(estado=Corrida.ANULADA)
    qs = qs.select_related("pista", "maquina", "producto__molde", "producto__familia")
    return [
        calc_cambios.Registro(pista=c.pista.numero, fecha=c.fecha, orden=c.orden, maquina=c.maquina.tipo,
                              molde=c.producto.clave_molde, combinada=c.grupo_combinado)
        for c in qs
    ]


def analisis_cambios(anio=None, ventana_dias=calc_cambios.VENTANA_MES):
    qs = Corrida.objects.exclude(estado=Corrida.ANULADA)
    if anio:
        qs = qs.filter(fecha__year=anio)
    return calc_cambios.analizar(registros_para_cambios(qs), float(param("cambio-maquina-h")), float(param("cambio-molde-h")),
                                 ventana_dias=ventana_dias)


def cambios_previstos(fecha):
    """Cambios de máquina y de molde que exigen las corridas de un día (aviso a la cuadrilla un día antes)."""
    from .models import EventoCambio

    activas = Corrida.objects.exclude(estado=Corrida.ANULADA).select_related("pista", "maquina", "producto__molde")
    del_dia = list(activas.filter(fecha=fecha).order_by("orden", "id"))
    avisos = []
    for c in del_dia:
        previa = activas.filter(pista=c.pista).filter(fecha__lt=fecha).order_by("-fecha", "-orden", "-id").first()
        if previa and previa.maquina.tipo != c.maquina.tipo:
            tipo = EventoCambio.E_A_V if c.maquina.tipo == "viguetera" else EventoCambio.V_A_E
            avisos.append({"corrida": c, "pista": c.pista.numero, "tipo": tipo,
                           "texto": f"{dict(EventoCambio.TIPOS_CAMBIO)[tipo]} en la pista {c.pista.numero}",
                           "meta_min": EventoCambio.META_MIN[tipo]})
    ext = [c for c in del_dia if c.maquina.tipo == "extrusora"]
    previa = activas.filter(maquina__tipo="extrusora", fecha__lt=fecha).order_by("-fecha", "-orden", "-id").first()
    molde = previa.producto.clave_molde if previa else None
    for c in ext:
        if molde is not None and c.producto.clave_molde != molde:
            avisos.append({"corrida": c, "pista": c.pista.numero, "tipo": EventoCambio.DE_MOLDE,
                           "texto": f"Cambio de molde {molde} → {c.producto.clave_molde} (pista {c.pista.numero})",
                           "meta_min": EventoCambio.META_MIN[EventoCambio.DE_MOLDE]})
        molde = c.producto.clave_molde
    return avisos


def comparar_ventanas(anio):
    qs = Corrida.objects.exclude(estado=Corrida.ANULADA).filter(fecha__year=anio)
    return calc_cambios.comparar_ventanas(registros_para_cambios(qs))
