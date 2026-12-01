"""
Calendario de días hábiles de la planta.

La planta trabaja de lunes a sábado: 313 días hábiles al año (365 − 52
domingos), que es la base de la demanda diaria media del Capítulo V
(Tabla 5.11). Los feriados no se modelan.
"""
from datetime import date, timedelta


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


def habiles_del_mes(anio, mes):
    """Días hábiles (lunes a sábado) de un mes, sin descontar feriados (Tabla 5.3)."""
    import calendar

    return sum(1 for d in range(1, calendar.monthrange(anio, mes)[1] + 1)
               if es_habil(date(anio, mes, d)))


def meses_desde(anio, mes, n):
    """Lista de (año, mes) de n meses consecutivos."""
    salida = []
    for _ in range(n):
        salida.append((anio, mes))
        mes += 1
        if mes > 12:
            anio, mes = anio + 1, 1
    return salida
