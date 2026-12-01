"""
Pronóstico de la demanda de vigueta (Capítulo V, apartado 5.2.1.1 a).

Método de descomposición (Heizer y Render, 2009)
-----------------------------------------------
    nivel            N  = venta media mensual del año base (2025: 63.965 ml)
    índice           Iₘ = venta del mes m / N
    índice suavizado Sₘ = (Iₘ₋₁ + Iₘ + Iₘ₊₁) / 3, circular (diciembre y enero son vecinos),
                          normalizado para que los doce sumen 12
    pronóstico       Fₘ = N × Sₘ

Control (Chase et al., 2009)
----------------------------
    error            eₜ = real − pronóstico
    MAD              media de |eₜ|
    señal de rastreo TS = Σ eₜ / MAD, con límite ±4

La señal se acumula desde el año base: sus errores de ajuste suman cero (los
índices están normalizados), de modo que el numerador recoge solo los meses
nuevos, y la MAD parte de la del ajuste y se actualiza con cada mes registrado.

Stock de seguridad de vigueta: SS = 1,65 × RMSE del promedio móvil de dos
meses validado de abril a diciembre (12.180 ml → unos 20.100 ml).
"""
from __future__ import annotations

import math

LIMITE_SENAL = 4.0
Z_95 = 1.65


def descomposicion(ventas):
    """ventas: 12 valores (enero a diciembre) del año base."""
    if len(ventas) != 12:
        raise ValueError("El pronóstico necesita las doce ventas mensuales del año base.")
    if any(v is None or v < 0 for v in ventas):
        raise ValueError("Las ventas mensuales deben ser números no negativos.")
    nivel = sum(ventas) / 12
    if nivel <= 0:
        raise ValueError("Las ventas del año base suman cero.")
    indices = [v / nivel for v in ventas]
    crudos = [(indices[i - 1] + indices[i] + indices[(i + 1) % 12]) / 3 for i in range(12)]
    factor = 12 / sum(crudos)
    suavizados = [c * factor for c in crudos]
    return {"nivel": nivel, "indices": indices, "suavizados": suavizados,
            "pronostico": [nivel * s for s in suavizados]}


def pronostico_mes(modelo, mes):
    """Pronóstico de un mes (1 a 12) con el modelo de descomposición."""
    return modelo["pronostico"][mes - 1]


def error_ajuste(ventas, modelo):
    errores = [v - f for v, f in zip(ventas, modelo["pronostico"])]
    return {"errores": errores, "MAD": sum(abs(e) for e in errores) / 12,
            "MAPE": 100 * sum(abs(e) / v for e, v in zip(errores, ventas) if v) / 12}


def senal_rastreo(errores_ajuste, errores_nuevos):
    """TS y MAD acumulados desde el año base. Devuelve también si sale de ±4."""
    todos = list(errores_ajuste) + list(errores_nuevos)
    mad = sum(abs(e) for e in todos) / len(todos) if todos else 0
    suma = sum(todos)
    ts = suma / mad if mad else 0.0
    return {"suma_errores": suma, "MAD": mad, "TS": ts, "fuera": abs(ts) > LIMITE_SENAL}


def promedio_movil(serie, n, desde=None):
    """Promedio móvil de n meses evaluado desde el índice ``desde`` (por defecto n)."""
    desde = n if desde is None else desde
    pron = [sum(serie[i - n:i]) / n for i in range(desde, len(serie))]
    errores = [serie[i] - p for i, p in zip(range(desde, len(serie)), pron)]
    k = len(errores)
    mad = sum(abs(e) for e in errores) / k
    return {"pronostico": pron, "errores": errores, "MAD": mad,
            "MAPE": 100 * sum(abs(e) / serie[i] for e, i in zip(errores, range(desde, len(serie)))) / k,
            "RMSE": math.sqrt(sum(e * e for e in errores) / k), "TS": sum(errores) / mad if mad else 0.0}


def stock_seguridad_vigueta(ventas, z=Z_95):
    """1,65 × RMSE del promedio móvil de dos meses validado de abril a diciembre."""
    pm2 = promedio_movil(ventas, 2, desde=3)
    return z * pm2["RMSE"], pm2
