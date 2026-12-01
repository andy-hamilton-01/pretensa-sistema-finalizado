"""
Conteo de cambios de máquina y de molde, reales y mínimos (Apéndice 3).

Reglas (idénticas a las del Capítulo IV del proyecto):

1. Cambio de MÁQUINA: se ordenan cronológicamente las corridas de cada pista
   (por fecha y orden de registro) y se cuenta un cambio cada vez que dos
   corridas consecutivas usan máquinas distintas (viguetera / extrusora).
2. Cambio de MOLDE: se ordenan todas las corridas de la extrusora y se cuenta
   un cambio cada vez que dos consecutivas usan moldes distintos (cada espesor
   de losa es un molde). No se cuentan los cambios entre las dos mitades de
   una pista combinada, que se hacen sin detener la pista.
3. MÍNIMO: dentro de cada ventana (el mes en el diagnóstico; la quincena en
   la propuesta del Capítulo V, Tabla 5.5) las corridas de una misma máquina (o molde) se
   agrupan. Si en el mes hay k grupos distintos, bastan k − 1 cambios, más uno
   si lo que abre el mes no coincide con lo que cerró el mes anterior. El orden
   de los grupos se elige por programación dinámica para encadenar los meses.

Con el registro de 2025 este módulo reproduce 83 cambios de máquina reales
(mínimo 33) y 76 de molde (mínimo 32).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

LUNES_REFERENCIA = date(2024, 12, 30)  # lunes de la semana ISO 1 de 2025: las ventanas empiezan en lunes
VENTANA_MES = 30  # 30 (o más) días = mes calendario, como en el Apéndice 3


@dataclass
class Registro:
    pista: int
    fecha: object  # date
    orden: int  # desempate dentro del día (orden de registro)
    maquina: str  # "viguetera" | "extrusora"
    molde: str  # clave de molde (p. ej. "LH 16/60"); para vigueta, "VP"
    combinada: str = ""  # identificador de pista combinada ("" si no lo es)


def _clave_tiempo(r):
    return (r.fecha, r.orden)


def cambios_maquina_por_pista(registros):
    """{pista: (corridas, cambios reales)}."""
    por_pista = defaultdict(list)
    for r in registros:
        por_pista[r.pista].append(r)
    resultado = {}
    for pista, lista in por_pista.items():
        lista.sort(key=_clave_tiempo)
        cambios = sum(1 for a, b in zip(lista, lista[1:]) if a.maquina != b.maquina)
        resultado[pista] = (len(lista), cambios)
    return resultado


def secuencia_extrusora(registros):
    return sorted((r for r in registros if r.maquina == "extrusora"), key=_clave_tiempo)


def cambios_molde(registros):
    """Cambios de molde reales de la extrusora (sin contar las pistas combinadas)."""
    seq = secuencia_extrusora(registros)
    cambios = 0
    for a, b in zip(seq, seq[1:]):
        if a.molde == b.molde:
            continue
        if a.combinada and a.combinada == b.combinada:
            continue  # dos mitades de una pista combinada
        cambios += 1
    return cambios


def minimo_agrupado(conjuntos_por_mes, inicial=None):
    """Mínimo de cambios agrupando por mes (programación dinámica).

    conjuntos_por_mes: lista ordenada de conjuntos de grupos usados en cada mes.
    Estado de la DP: grupo con el que termina el mes. Costo de un mes con k
    grupos: (k − 1) + 1 si el grupo inicial difiere del final del mes previo.
    """
    infinito = float("inf")
    dp = {inicial: 0}
    for grupos in conjuntos_por_mes:
        if not grupos:
            continue
        nuevo = {}
        for final_previo, costo in dp.items():
            for inicio in grupos:
                for fin in grupos:
                    if len(grupos) > 1 and inicio == fin:
                        continue
                    c = costo + (len(grupos) - 1) + (1 if final_previo is not None and inicio != final_previo else 0)
                    if c < nuevo.get(fin, infinito):
                        nuevo[fin] = c
        dp = nuevo
    return int(min(dp.values())) if dp else 0


def clave_ventana(fecha, ventana_dias=VENTANA_MES):
    """Ventana de agrupamiento de una fecha: mes calendario (≥ 28 días) o bloques de n días desde un lunes
    (7 = semana ISO; 14 = quincena de dos semanas). Reproduce la Tabla 5.5."""
    if ventana_dias >= 28:
        return (fecha.year, fecha.month)
    return (fecha - LUNES_REFERENCIA).days // ventana_dias


def espera_maxima(ventana_dias):
    """Días hábiles (lunes a sábado) que un pedido puede esperar dentro de la ventana (Tabla 5.5: 6, 12, 26)."""
    return round(ventana_dias * 6 / 7)


def _meses(registros, atributo, ventana_dias=VENTANA_MES):
    meses = defaultdict(set)
    for r in registros:
        meses[clave_ventana(r.fecha, ventana_dias)].add(getattr(r, atributo))
    return [meses[k] for k in sorted(meses)]


def comparar_ventanas(registros, ventanas=(7, 14, VENTANA_MES), plazo_habiles=15):
    """Tabla 5.5: cambios mínimos de máquina y de molde según la ventana de agrupamiento."""
    registros = list(registros)
    actual = analizar(registros)
    total0 = actual["maquina"]["reales"] + actual["molde"]["reales"]
    filas = [{"ventana": None, "nombre": "Situación actual", "maquina": actual["maquina"]["reales"],
              "molde": actual["molde"]["reales"], "total": total0, "reduccion": None, "espera": None, "respeta": None}]
    nombres = {7: "Semanal", 14: "Quincenal (propuesta)", VENTANA_MES: "Mensual (cota del diagnóstico)"}
    for v in ventanas:
        a = analizar(registros, ventana_dias=v)
        total = a["maquina"]["minimos"] + a["molde"]["minimos"]
        espera = espera_maxima(v)
        filas.append({"ventana": v, "nombre": nombres.get(v, f"{v} días"), "maquina": a["maquina"]["minimos"],
                      "molde": a["molde"]["minimos"], "total": total,
                      "reduccion": 100 * (total0 - total) / total0 if total0 else None,
                      "espera": espera, "respeta": espera <= plazo_habiles})
    return filas


def analizar(registros, horas_maquina=1.5, horas_molde=0.5, ventana_dias=VENTANA_MES):
    """Resumen completo de cambios reales, mínimos, evitables y horas (mínimos según la ventana)."""
    registros = list(registros)
    por_pista = []
    total_real = total_min = 0
    reales = cambios_maquina_por_pista(registros)
    for pista in sorted(reales):
        corridas, real = reales[pista]
        minimo = minimo_agrupado(_meses([r for r in registros if r.pista == pista], "maquina", ventana_dias))
        total_real += real
        total_min += minimo
        por_pista.append({
            "pista": pista, "corridas": corridas, "reales": real, "minimos": minimo,
            "evitables": real - minimo, "horas_evitables": (real - minimo) * horas_maquina,
        })
    ext = secuencia_extrusora(registros)
    molde_real = cambios_molde(registros)
    molde_min = minimo_agrupado(_meses(ext, "molde", ventana_dias))
    combinadas = len({r.combinada for r in ext if r.combinada})
    return {
        "por_pista": por_pista,
        "maquina": {"corridas": len(registros), "reales": total_real, "minimos": total_min,
                    "evitables": total_real - total_min, "horas": total_real * horas_maquina,
                    "horas_evitables": (total_real - total_min) * horas_maquina},
        "molde": {"corridas": len(ext), "reales": molde_real, "minimos": molde_min,
                  "evitables": molde_real - molde_min, "horas": molde_real * horas_molde,
                  "horas_evitables": (molde_real - molde_min) * horas_molde,
                  "combinadas_excluidas": combinadas},
        "horas_totales": total_real * horas_maquina + molde_real * horas_molde,
        "horas_evitables": (total_real - total_min) * horas_maquina + (molde_real - molde_min) * horas_molde,
    }
