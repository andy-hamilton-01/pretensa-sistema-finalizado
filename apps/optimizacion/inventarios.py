"""
Cálculos de inventario: clasificación ABC, punto de reorden y stock de seguridad,
y stock de emergencia del producto terminado.

Punto de reorden (Chapman, 2006; Ballou, 2004)
----------------------------------------------
    ROP = d̄ · L + SS
    SS  = z · σd · √L                         (plazo constante)
    SS  = z · √(L · σd² + d̄² · σL²)           (si se conoce la variabilidad del plazo)

d̄ y σd: media y desviación del consumo diario; L y σL: media y desviación del
plazo de reposición en días (fecha de recepción − fecha de pedido de las
órdenes de compra); z: valor de la normal estándar para el nivel de servicio.
"""
from __future__ import annotations

import math
from statistics import NormalDist, mean, pstdev


def z_nivel_servicio(nivel):
    nivel = float(nivel)
    if not 0.5 <= nivel < 1:
        raise ValueError("El nivel de servicio debe estar entre 0,5 y 1.")
    return NormalDist().inv_cdf(nivel)


def punto_reorden(consumos_diarios, plazos_dias=None, plazo_defecto=7.0, nivel_servicio=0.95):
    """Calcula ROP y SS. Devuelve también los datos usados para mostrar la fórmula."""
    consumos = [float(x) for x in consumos_diarios]
    d = mean(consumos) if consumos else 0.0
    sd = pstdev(consumos) if len(consumos) > 1 else 0.0
    plazos = [float(x) for x in (plazos_dias or [])]
    if plazos:
        L = mean(plazos)
        sL = pstdev(plazos) if len(plazos) > 1 else 0.0
        origen_L = f"{len(plazos)} órdenes de compra"
    else:
        L, sL, origen_L = float(plazo_defecto), 0.0, "plazo supuesto (sin órdenes de compra registradas)"
    z = z_nivel_servicio(nivel_servicio)
    if sL > 0:
        ss = z * math.sqrt(L * sd ** 2 + d ** 2 * sL ** 2)
        formula = "SS = z·√(L·σd² + d̄²·σL²)"
    else:
        ss = z * sd * math.sqrt(L)
        formula = "SS = z·σd·√L"
    return {
        "d_media": d, "sigma_d": sd, "L": L, "sigma_L": sL, "z": z, "nivel_servicio": float(nivel_servicio),
        "SS": ss, "ROP": d * L + ss, "formula_ss": formula, "origen_L": origen_L, "dias_observados": len(consumos),
    }


def clasificacion_abc(items, limite_a=80.0, limite_b=95.0):
    """items: lista de (clave, valor anual). Devuelve filas ordenadas con clase.

    Un insumo es A si el acumulado ANTES de sumarlo es menor que el límite A;
    B si es menor que el límite B; C en otro caso. Los insumos sin valor
    (sin precio) quedan en C.
    """
    con_valor = sorted([(k, float(v)) for k, v in items if v], key=lambda x: -x[1])
    sin_valor = [k for k, v in items if not v]
    total = sum(v for _, v in con_valor) or 1.0
    filas, acumulado = [], 0.0
    for clave, valor in con_valor:
        previo = acumulado
        acumulado += 100 * valor / total
        clase = "A" if previo < limite_a else "B" if previo < limite_b else "C"
        filas.append({"clave": clave, "valor": valor, "porcentaje": 100 * valor / total,
                      "acumulado": acumulado, "clase": clase})
    for clave in sin_valor:
        filas.append({"clave": clave, "valor": None, "porcentaje": None, "acumulado": None, "clase": "C"})
    return filas


def stock_emergencia(longitud_m, camada=14, camadas_comercial=10, camadas_mayor=5,
                     rango_min=3.5, rango_max=5.0):
    """Piezas de stock de emergencia de una longitud de vigueta (0 si no aplica)."""
    longitud = float(longitud_m)
    if rango_min <= longitud <= rango_max:
        return int(camadas_comercial * camada)
    if longitud > rango_max:
        return int(camadas_mayor * camada)
    return 0
