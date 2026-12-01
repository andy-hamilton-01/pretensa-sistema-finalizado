"""
Programa maestro de producción con verificación de capacidad y requerimiento
bruto de materiales (Capítulo V, apartado 5.2.1.1 b y c; Tablas 5.3 y 5.4).

    corridas de vigueta     = ⌈(pronóstico + ajuste del stock de seguridad) / ml por corrida⌉
    producción programada   = corridas × ml por corrida (2.272,75 ml, media de 2025)
    utilización viguetera   = corridas de vigueta / (días hábiles × corridas por día de la viguetera)
    utilización extrusora   = corridas de premoldeado / (días hábiles × corridas por día de la extrusora)
    ocupación de las pistas = corridas totales / (días hábiles × 7 pistas)
    límite de planta        = días hábiles × corridas por día de la planta (si la empresa lo fija)

    hormigón = corridas × 16,7 m³; cemento, arena y grava = hormigón × dosificación;
    acero    = producción (ml) × 0,578 kg/ml
"""
from __future__ import annotations

import math


def programa_maestro(meses, ml_por_corrida=2272.75):
    """meses: lista de dicts con anio, mes, dias, pronostico, ajuste (ml, opcional), premoldeado (corridas),
    cap_viguetera, cap_extrusora (por día), pistas y cap_planta (por día o None)."""
    filas = []
    for m in meses:
        objetivo = max(0.0, m["pronostico"] + m.get("ajuste", 0.0))
        vig = math.ceil(objetivo / ml_por_corrida - 1e-9) if objetivo else 0
        pre = m.get("premoldeado", 0)
        dias = m["dias"]
        cap_vig = dias * m["cap_viguetera"]
        cap_ext = dias * m["cap_extrusora"]
        cap_pistas = dias * m["pistas"]
        cap_planta = dias * m["cap_planta"] if m.get("cap_planta") else None
        total = vig + pre
        fila = {
            **m, "corridas_vigueta": vig, "produccion_ml": vig * ml_por_corrida, "corridas_total": total,
            "util_viguetera": 100 * vig / cap_vig if cap_vig else None,
            "util_extrusora": 100 * pre / cap_ext if cap_ext else None,
            "ocup_pistas": 100 * total / cap_pistas if cap_pistas else None,
            "capacidad_planta": cap_planta,
            "util_planta": 100 * total / cap_planta if cap_planta else None,
        }
        fila["sobrecarga"] = [nombre for nombre, carga, cap in (
            ("viguetera", vig, cap_vig), ("extrusora", pre, cap_ext), ("pistas", total, cap_pistas),
            ("planta", total, cap_planta)) if cap is not None and carga > cap]
        fila["sin_capacidad"] = bool(fila["sobrecarga"])
        filas.append(fila)
    return filas


def totales(filas):
    dias = sum(f["dias"] for f in filas)
    vig = sum(f["corridas_vigueta"] for f in filas)
    pre = sum(f.get("premoldeado", 0) for f in filas)
    cap_vig = sum(f["dias"] * f["cap_viguetera"] for f in filas)
    cap_ext = sum(f["dias"] * f["cap_extrusora"] for f in filas)
    cap_pis = sum(f["dias"] * f["pistas"] for f in filas)
    return {"dias": dias, "pronostico": sum(f["pronostico"] for f in filas), "corridas_vigueta": vig,
            "produccion_ml": sum(f["produccion_ml"] for f in filas), "premoldeado": pre,
            "util_viguetera": 100 * vig / cap_vig if cap_vig else None,
            "util_extrusora": 100 * pre / cap_ext if cap_ext else None,
            "ocup_pistas": 100 * (vig + pre) / cap_pis if cap_pis else None,
            "meses_sin_capacidad": sum(1 for f in filas if f["sin_capacidad"])}


def explosion(corridas, produccion_ml, m3_por_corrida=16.7, dosificacion=None, acero_kg_ml=0.578):
    """Requerimiento bruto de una cantidad de corridas de vigueta.

    dosificacion: {clave: cantidad por m³} (cemento kg, arena m³, grava m³…)."""
    dosificacion = dosificacion or {"cemento_kg": 357, "arena_m3": 0.87, "grava_m3": 0.55}
    hormigon = corridas * m3_por_corrida
    req = {"hormigon_m3": hormigon}
    for clave, por_m3 in dosificacion.items():
        req[clave] = hormigon * por_m3
    req["acero_kg"] = produccion_ml * acero_kg_ml
    return req
