"""
Tablero de indicadores de gestión (Capítulo V, apartado 5.2.1.6; Tabla 5.14).

Trece indicadores agrupados por el componente de la propuesta que los mueve.
Cada uno se calcula con datos que el sistema ya registra en su origen.

Semáforo
--------
- Resultado: verde si cumple la meta; amarillo si está a menos del 10 % de ella;
  rojo en los demás casos.
- Alerta (señal de rastreo, cobertura): verde dentro del límite; rojo apenas sale.
- Control (utilización de la viguetera): sin meta; rojo solo si la carga supera la capacidad.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from statistics import mean

from django.db.models import Sum

from apps.catalogo.calendario import habiles_del_mes, meses_desde
from apps.catalogo.models import CapacidadPlanta, Insumo, param
from apps.cuentas import roles as R
from apps.inventario import servicios as inv
from apps.inventario.models import MovimientoInventario, MovimientoProductoTerminado
from apps.optimizacion import cambios as calc_cambios
from apps.pedidos.models import Pedido
from apps.produccion import servicios as prod
from apps.produccion.models import Corrida, EventoCambio, MuestreoCuadrilla

MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
HORAS_TRANSCRIPCION_2025 = 104  # Tabla 4.14: horas al año para transcribir el cuaderno a Excel
REGISTROS_2025 = 468

TODOS = [R.GERENCIA, R.CONSULTA]


@dataclass
class Indicador:
    numero: int
    nombre: str
    componente: str
    calculo: str
    frecuencia: str
    linea_base: str
    meta_texto: str
    origen: str
    unidad: str
    tipo: str  # resultado | alerta | control
    sentido: str  # mayor | menor | rango
    meta: float | None
    roles: list = field(default_factory=list)
    nota: str = ""


INDICADORES = [
    Indicador(1, "Aprovechamiento del material", "Regla de combinación", "Metros efectivos / (efectivos + remanente)",
              "Mensual", "98,7 %", "98,9 %", "Cierre de corrida", "%", "resultado", "mayor", 98.9, [R.LABORATORIO]),
    Indicador(2, "Fracción evitable del remanente", "Regla de combinación", "Excedente sobre el mínimo técnico / remanente",
              "Mensual", "19,5 %", "3,6 %", "Cierre de corrida", "%", "resultado", "menor", 3.6, [R.LABORATORIO]),
    Indicador(3, "Cambios necesarios sobre cambios realizados", "Secuenciación y cambio",
              "Cambios mínimos / cambios reales", "Quincenal", "40,9 %", "63,7 %", "Programa y registro de cambios", "%",
              "resultado", "mayor", 63.7, [R.PISTA]),
    Indicador(4, "Duración media del cambio de máquina", "Secuenciación y cambio",
              "Promedio de la hora de fin menos la de inicio", "Mensual", "41 min", "29 min", "Registro de cambios", "min",
              "resultado", "menor", 29.0, [R.PISTA]),
    Indicador(5, "Ocupación de la cuadrilla en el cambio", "Secuenciación y cambio",
              "Minutos-hombre en operación y transporte / totales", "Trimestral, por muestreo", "45 %", "54 %",
              "Observación en planta", "%", "resultado", "mayor", 54.0, [R.PISTA]),
    Indicador(6, "Utilización de la viguetera", "Plan maestro", "Corridas programadas / capacidad", "Mensual", "36,1 %",
              "Control, sin meta", "Programa maestro", "%", "control", "menor", 100.0, [],
              "No se busca aumentarla: se comprueba que la carga no se acerque al límite de la capacidad."),
    Indicador(7, "Señal de rastreo del pronóstico", "Plan maestro", "Suma de errores / desviación media absoluta", "Mensual",
              "0,28", "Entre −4 y +4", "Ventas registradas", "", "alerta", "rango", 4.0, [],
              "Si sale de ±4, revise el nivel del pronóstico."),
    Indicador(8, "Cobertura de cemento y acero", "Inventarios", "Saldo / consumo diario programado", "Diaria",
              "Sin registro", "No menor que el plazo de reposición", "Inventario", "días", "alerta", "mayor", None,
              [R.ALMACEN], "Si la cobertura es menor que el plazo, adelante el pedido."),
    Indicador(9, "Diferencia de inventario", "Inventarios", "(Saldo del sistema − conteo físico) / saldo", "Mensual",
              "Sin registro", "≤ 2 %", "Inventario y conteo", "%", "resultado", "menor", 2.0, [R.ALMACEN, R.DESPACHO],
              "Meta propuesta que la empresa deberá validar."),
    Indicador(10, "Cumplimiento de la vigueta", "Seguimiento de pedidos", "Pedidos entregados en plazo / pedidos", "Mensual",
              "85,7 %", "95 %", "Pedidos", "%", "resultado", "mayor", 95.0, [R.COMERCIAL, R.DESPACHO]),
    Indicador(11, "Cumplimiento de los premoldeados", "Seguimiento de pedidos",
              "Pedidos entregados en la fecha comprometida / pedidos", "Mensual", "66,7 %", "90 %", "Pedidos", "%",
              "resultado", "mayor", 90.0, [R.COMERCIAL, R.DESPACHO], "Meta de gestión que la empresa deberá validar."),
    Indicador(12, "Pedidos con fecha comprometida", "Seguimiento de pedidos", "Pedidos con fecha registrada / pedidos",
              "Mensual", "0 %", "100 %", "Pedidos", "%", "resultado", "mayor", 100.0, [R.COMERCIAL]),
    Indicador(13, "Transcripción manual", "Sistema web", "Horas dedicadas a transcribir registros", "Anual", "104 h", "0 h",
              "Registro en origen", "h", "resultado", "menor", 0.0, [R.LABORATORIO]),
]


def semaforo(ind, valor, limite=None):
    """verde | amarillo | rojo | control | sin_dato."""
    if valor is None:
        return "sin_dato"
    if ind.tipo == "alerta":
        if ind.sentido == "rango":
            return "verde" if abs(valor) <= ind.meta else "rojo"
        return "verde" if limite is None or valor >= limite else "rojo"
    if ind.tipo == "control":
        return "rojo" if valor > ind.meta else "control"
    meta = ind.meta
    if ind.sentido == "mayor":
        if valor >= meta:
            return "verde"
        return "amarillo" if valor >= meta * 0.9 else "rojo"
    if valor <= meta:
        return "verde"
    return "amarillo" if valor <= (meta * 1.1 if meta else 0.1 * HORAS_TRANSCRIPCION_2025) else "rojo"


def visibles(usuario):
    """Indicadores que ve cada área (Cuadro 4.3); gerencia y consulta, el tablero completo."""
    if R.tiene_rol(usuario, TODOS + [R.ADMIN]):
        return INDICADORES
    return [i for i in INDICADORES if R.tiene_rol(usuario, i.roles)]


# ---------------------------------------------------------------------------
# Cálculo mensual de cada indicador
# ---------------------------------------------------------------------------

def _corridas_mes(anio, mes):
    return Corrida.objects.filter(estado=Corrida.CERRADA, fecha__year=anio, fecha__month=mes).select_related("producto__familia")


def _i1_i2(anio, mes):
    ml = rem = evit = Decimal(0)
    for c in _corridas_mes(anio, mes):
        ml += c.ml_efectivos
        rem += c.remanente_total_m
        evit += c.remanente_evitable_m
    aprov = float(100 * ml / (ml + rem)) if ml + rem else None
    frac = float(100 * evit / rem) if rem else None
    return aprov, frac


def _i3(anio, mes):
    qs = Corrida.objects.exclude(estado=Corrida.ANULADA).filter(fecha__year=anio, fecha__month=mes)
    regs = prod.registros_para_cambios(qs)
    if not regs:
        return None
    a = calc_cambios.analizar(regs)  # mínimo agrupando en el mes (cota del Apéndice 3)
    reales = a["maquina"]["reales"] + a["molde"]["reales"]
    minimos = a["maquina"]["minimos"] + a["molde"]["minimos"]
    return 100.0 * minimos / reales if reales else 100.0


def _i4(anio, mes):
    d = [e.duracion_min for e in EventoCambio.objects.filter(tipo=EventoCambio.MAQUINA, fin__year=anio, fin__month=mes)]
    return round(mean(d), 1) if d else None


def _i5(anio, mes):
    trimestre = (mes - 1) // 3
    qs = MuestreoCuadrilla.objects.filter(fecha__year=anio, fecha__month__gte=3 * trimestre + 1, fecha__month__lte=mes)
    m = qs.order_by("-fecha", "-id").first()
    return m.ocupacion if m else None


def _i6(anio, mes):
    vistos = set()
    for c in Corrida.objects.exclude(estado=Corrida.ANULADA).filter(fecha__year=anio, fecha__month=mes,
                                                                      producto__familia__es_vigueta=True):
        vistos.add(c.grupo_combinado or c.pk)
    if not vistos:
        return None
    cap = CapacidadPlanta.vigente(date(anio, mes, 1))
    por_dia = cap.corridas_dia_viguetera if cap else 3
    return 100.0 * len(vistos) / (habiles_del_mes(anio, mes) * por_dia)


def _i7(anio, mes, seguimiento):
    if seguimiento is None:
        return None
    filas = [f for f in seguimiento["filas"] if (f["anio"], f["mes"]) <= (anio, mes)]
    return filas[-1]["TS"] if filas else None


def _saldo_al_cierre(insumo, anio, mes):
    ultimo = MovimientoInventario.objects.filter(insumo=insumo, fecha__date__lt=_primer_dia_siguiente(anio, mes)) \
        .order_by("-fecha", "-id").first()
    return float(ultimo.saldo_resultante) if ultimo else None


def _primer_dia_siguiente(anio, mes):
    return date(anio + (mes == 12), mes % 12 + 1, 1)


def _i8(anio, mes, actual):
    """Cobertura mínima (días) de cemento y acero y su plazo de reposición. Mes en curso: con el consumo programado;
    meses cerrados: saldo al cierre / consumo medio diario del mes."""
    resultados = []
    for codigo in ("CEM", "ACE"):
        ins = Insumo.objects.filter(codigo=codigo).first()
        if not ins:
            continue
        L, _, _ = inv.plazo_tres_puntos(ins)
        if actual:
            p = inv.politica_insumo(ins)
            if p["cobertura_dias"] is not None and (p["saldo"] or p["d"]):
                resultados.append((p["cobertura_dias"], L, ins.nombre))
            continue
        consumo = -(ins.movimientos.filter(tipo=MovimientoInventario.CONSUMO, fecha__year=anio, fecha__month=mes)
                    .aggregate(t=Sum("cantidad"))["t"] or 0)
        saldo = _saldo_al_cierre(ins, anio, mes)
        if consumo and saldo is not None:
            resultados.append((saldo / (float(consumo) / habiles_del_mes(anio, mes)), L, ins.nombre))
    if not resultados:
        return None, None, ""
    cobertura, L, nombre = min(resultados, key=lambda r: r[0] - r[1])
    return cobertura, L, nombre


def _i9(anio, mes):
    """Promedio de |saldo del sistema − conteo| / saldo del sistema en los conteos del mes (materia prima y patio)."""
    difs = []
    for m in MovimientoInventario.objects.filter(tipo=MovimientoInventario.AJUSTE, fecha__year=anio, fecha__month=mes):
        sistema = m.saldo_resultante - m.cantidad
        if sistema > 0:
            difs.append(float(abs(m.cantidad) / sistema))
    for m in MovimientoProductoTerminado.objects.filter(tipo=MovimientoProductoTerminado.AJUSTE, fecha__year=anio,
                                                        fecha__month=mes):
        sistema = m.saldo_resultante - m.cantidad
        if sistema > 0:
            difs.append(abs(m.cantidad) / sistema)
    return 100 * mean(difs) if difs else None


def _i10_i11(anio, mes):
    vig, pre = [], []
    for p in Pedido.objects.filter(estado=Pedido.DESPACHADO).prefetch_related("lineas__producto__familia", "despachos"):
        real = p.fecha_despacho_real
        if not real or (real.year, real.month) != (anio, mes):
            continue
        (pre if p.es_premoldeado else vig).append(bool(p.cumplio_comprometida))
    pct = lambda xs: 100.0 * sum(xs) / len(xs) if xs else None
    return pct(vig), pct(pre), len(vig), len(pre)


def _i12(anio, mes):
    qs = Pedido.objects.filter(fecha_confirmacion__year=anio, fecha_confirmacion__month=mes)
    n = qs.count()
    return 100.0 * qs.exclude(fecha_comprometida=None).count() / n if n else None


def _i13(anio):
    """Horas de transcripción: registros que se cargaron desde el Excel (cuaderno → Excel) × 104 h / 468."""
    total = Corrida.objects.filter(fecha__year=anio, estado=Corrida.CERRADA).count()
    if not total:
        return None
    transcritos = Corrida.objects.filter(fecha__year=anio, origen="historico_2025").count()
    return HORAS_TRANSCRIPCION_2025 * transcritos / REGISTROS_2025


def calcular_mes(anio, mes, seguimiento=None, actual=False):
    aprov, frac = _i1_i2(anio, mes)
    cob, L, cob_nombre = _i8(anio, mes, actual)
    vig, pre, n_vig, n_pre = _i10_i11(anio, mes)
    return {
        1: aprov, 2: frac, 3: _i3(anio, mes), 4: _i4(anio, mes), 5: _i5(anio, mes), 6: _i6(anio, mes),
        7: _i7(anio, mes, seguimiento), 8: cob, 9: _i9(anio, mes), 10: vig, 11: pre, 12: _i12(anio, mes),
        13: _i13(anio), "_limite8": L, "_detalle8": cob_nombre, "_n10": n_vig, "_n11": n_pre,
    }


def tablero_gestion(anio, mes, usuario=None, hoy=None):
    """Valor del mes, semáforo y evolución de los últimos doce meses de cada indicador visible."""
    from django.utils import timezone

    from apps.produccion import planificacion

    hoy = hoy or timezone.localdate()
    try:
        seguimiento = planificacion.seguimiento()
    except ValueError:
        seguimiento = None
    periodos = meses_desde(*_restar_meses(anio, mes, 11), 12)
    valores = {(a, m): calcular_mes(a, m, seguimiento, actual=(a, m) == (hoy.year, hoy.month)) for a, m in periodos}
    actual = valores[(anio, mes)]
    lista = visibles(usuario) if usuario is not None else INDICADORES
    filas = []
    for ind in lista:
        valor = actual[ind.numero]
        limite = actual["_limite8"] if ind.numero == 8 else None
        estado = semaforo(ind, valor, limite)
        serie = [valores[p][ind.numero] for p in periodos]
        meta_txt = ind.meta_texto
        if ind.numero == 8 and limite is not None:
            meta_txt = f"≥ {limite:.2f} días (plazo de reposición)".replace(".", ",")
        filas.append({"ind": ind, "valor": valor, "estado": estado, "serie": serie, "meta_txt": meta_txt,
                      "detalle": _detalle(ind.numero, actual), "aviso": ind.tipo == "alerta" and estado == "rojo"})
    grupos = defaultdict(list)
    for f in filas:
        grupos[f["ind"].componente].append(f)
    return {"anio": anio, "mes": mes, "nombre_mes": f"{MESES[mes - 1]} {anio}", "filas": filas,
            "grupos": list(grupos.items()), "etiquetas": [f"{MESES[m - 1]} {str(a)[2:]}" for a, m in periodos],
            "avisos": [f for f in filas if f["aviso"]],
            "resumen": {e: sum(1 for f in filas if f["estado"] == e) for e in ("verde", "amarillo", "rojo", "sin_dato")}}


def _detalle(numero, actual):
    if numero == 8 and actual["_detalle8"]:
        return f"{actual['_detalle8']}: la de menor holgura"
    if numero == 10 and actual["_n10"]:
        return f"{actual['_n10']} pedidos despachados en el mes"
    if numero == 11 and actual["_n11"]:
        return f"{actual['_n11']} pedidos despachados en el mes"
    return ""


def _restar_meses(anio, mes, n):
    total = anio * 12 + (mes - 1) - n
    return total // 12, total % 12 + 1


def exportar_filas(datos):
    """Filas para la hoja de cálculo del reporte mensual."""
    encabezado = ["N.º", "Indicador", "Componente", "Cálculo", "Frecuencia", "Línea base", "Meta", "Origen del dato",
                  f"Valor {datos['nombre_mes']}", "Semáforo"] + datos["etiquetas"]
    filas = []
    for f in datos["filas"]:
        i = f["ind"]
        filas.append([i.numero, i.nombre, i.componente, i.calculo, i.frecuencia, i.linea_base, f["meta_txt"], i.origen,
                      None if f["valor"] is None else round(f["valor"], 2), f["estado"].replace("_", " ")]
                     + [None if v is None else round(v, 2) for v in f["serie"]])
    return encabezado, filas
