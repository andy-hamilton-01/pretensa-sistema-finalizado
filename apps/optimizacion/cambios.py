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
3. MÍNIMO: dentro de cada mes las corridas de una misma máquina (o molde) se
   agrupan. Si en el mes hay k grupos distintos, bastan k − 1 cambios, más uno
   si lo que abre el mes no coincide con lo que cerró el mes anterior. El orden
   de los grupos se elige por programación dinámica para encadenar los meses.

Con el registro de 2025 este módulo reproduce 83 cambios de máquina reales
(mínimo 33) y 76 de molde (mínimo 32).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass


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


def _meses(registros, atributo):
    meses = defaultdict(set)
    for r in registros:
        meses[(r.fecha.year, r.fecha.month)].add(getattr(r, atributo))
    return [meses[k] for k in sorted(meses)]


def analizar(registros, horas_maquina=1.5, horas_molde=0.5):
    """Resumen completo de cambios reales, mínimos, evitables y horas."""
    registros = list(registros)
    por_pista = []
    total_real = total_min = 0
    reales = cambios_maquina_por_pista(registros)
    for pista in sorted(reales):
        corridas, real = reales[pista]
        minimo = minimo_agrupado(_meses([r for r in registros if r.pista == pista], "maquina"))
        total_real += real
        total_min += minimo
        por_pista.append({
            "pista": pista, "corridas": corridas, "reales": real, "minimos": minimo,
            "evitables": real - minimo, "horas_evitables": (real - minimo) * horas_maquina,
        })
    ext = secuencia_extrusora(registros)
    molde_real = cambios_molde(registros)
    molde_min = minimo_agrupado(_meses(ext, "molde"))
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
