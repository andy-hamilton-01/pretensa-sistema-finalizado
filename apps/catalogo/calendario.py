"""
Calendario de días hábiles de la planta.

La planta trabaja de lunes a sábado: 313 días hábiles al año (365 − 52
domingos), que es la base de la demanda diaria media del Capítulo V
(Tabla 5.11). Los feriados no se modelan.
"""
from datetime import timedelta


def es_habil(fecha):
    return fecha.weekday() != 6  # domingo


def sumar_habiles(fecha, n):
    """Fecha que resulta de avanzar ``n`` días hábiles desde ``fecha`` (n ≥ 0).

    Con n = 0 devuelve ``fecha`` si es hábil o el siguiente día hábil."""
    dia = fecha
    while not es_habil(dia):
        dia += timedelta(days=1)
    for _ in range(int(n)):
        dia += timedelta(days=1)
        while not es_habil(dia):
            dia += timedelta(days=1)
    return dia


def habil_siguiente(fecha):
    """El día hábil siguiente a ``fecha``."""
    return sumar_habiles(fecha + timedelta(days=1), 0)


def habiles_entre(desde, hasta):
    """Días hábiles en el intervalo (desde, hasta]."""
    n, dia = 0, desde
    while dia < hasta:
        dia += timedelta(days=1)
        n += es_habil(dia)
    return n
