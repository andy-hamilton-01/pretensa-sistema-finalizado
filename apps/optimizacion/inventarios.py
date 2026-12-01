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


# ---------------------------------------------------------------------------
# Modelo de la clase A del Capítulo V (apartado 5.2.1.4, Tablas 5.11 y 5.12)
# ---------------------------------------------------------------------------
Z_95 = 1.65  # valor que usa el Capítulo V para un nivel de servicio del 95 %


def plazo_tres_puntos(minimo, probable, maximo):
    """Plazo medio y desviación por el método de tres puntos (Taha, 2012).

        L  = (a + 4m + b) / 6        σL = (b − a) / 6
    """
    a, m, b = float(minimo), float(probable), float(maximo)
    if not a <= m <= b:
        raise ValueError("El plazo debe cumplir mínimo ≤ más probable ≤ máximo.")
    return (a + 4 * m + b) / 6, (b - a) / 6


def stock_seguridad_plazo(demanda_diaria, sigma_plazo, z=Z_95):
    """SS = z · d · σL: como el consumo lo fija el programa maestro, el SS cubre solo la variación del plazo."""
    return z * float(demanda_diaria) * float(sigma_plazo)


def lote_economico(demanda_anual, costo_pedir, costo_mantener_unidad):
    """EOQ = √(2·D·S / H)."""
    if costo_mantener_unidad <= 0:
        raise ValueError("El costo de mantener debe ser mayor que cero.")
    return math.sqrt(2 * float(demanda_anual) * float(costo_pedir) / float(costo_mantener_unidad))


def modelo_clase_a(demanda_anual, dias_habiles, precio, minimo, probable, maximo, costo_pedir=100.0,
                   tasa_mantener=0.15, capacidad_almacen=None, lote_fijado=None, demanda_diaria=None, z=Z_95):
    """Parámetros y resultados de la Tabla 5.11 para un insumo.

    demanda_diaria: si se indica (consumo programado), reemplaza a la media anual en el SS y el ROP.
    """
    d = float(demanda_diaria) if demanda_diaria is not None else float(demanda_anual) / dias_habiles
    L, sL = plazo_tres_puntos(minimo, probable, maximo)
    H = float(precio) * tasa_mantener
    eoq = lote_economico(demanda_anual, costo_pedir, H)
    ss = stock_seguridad_plazo(d, sL, z)
    if lote_fijado:
        lote, origen_lote = float(lote_fijado), "fijado por la gerencia"
    elif capacidad_almacen and ss + eoq > float(capacidad_almacen):
        lote, origen_lote = float(capacidad_almacen) - ss, "limitado por el almacén"
    else:
        lote, origen_lote = eoq, "lote económico"
    maximo_existencia = ss + lote
    return {
        "d": d, "L": L, "sigma_L": sL, "H": H, "EOQ": eoq, "lote": lote, "origen_lote": origen_lote,
        "SS": ss, "ROP": d * L + ss, "maximo": maximo_existencia, "pedidos_anio": float(demanda_anual) / lote,
        "excede_almacen": bool(capacidad_almacen and maximo_existencia > float(capacidad_almacen) + 1e-9),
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
