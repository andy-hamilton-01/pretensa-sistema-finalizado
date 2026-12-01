"""Datos del Capítulo V (versión 52) para una base que ya existía.

Una instalación anterior no vuelve a ejecutar «sembrar»: esta migración deja el
catálogo con los valores del capítulo sin tocar lo que el usuario registró.
- Ventas mensuales de vigueta de 2025 (Tabla 3.9), si no están.
- Capacidad de la planta vigente desde 2025 (3 y 3 corridas por día), si no hay ninguna.
- Mínimos técnicos de la Tabla 4.3 y extrusora de 3 corridas por día (Tabla 5.3).
- Lote, almacén y umbrales de la Tabla 5.11 y del Cuadro 5.2, solo si están vacíos.
"""
from datetime import date
from decimal import Decimal

from django.db import migrations

VENTAS_2025 = [83401, 76885, 68488, 59002, 74507, 46706, 62925, 44189, 50817, 59332, 62811, 78521]
MINIMOS = {"VP": "1.70", "LH": "3.75", "PM": "5.67", "LAM": "1.70", "COR": "6.50"}
INSUMOS = {  # código: (lote adoptado, capacidad del almacén, umbral de la gerencia, demanda anual)
    "CEM": ("27660", "40000", "10000", "2768535"), "ACE": (None, None, "2000", "447262"),
    "ARE": (None, None, "60", None), "GRA": (None, None, "60", None),
}


def cargar(apps, schema_editor):
    VentaMensual = apps.get_model("produccion", "VentaMensual")
    CapacidadPlanta = apps.get_model("catalogo", "CapacidadPlanta")
    Familia = apps.get_model("catalogo", "Familia")
    Maquina = apps.get_model("catalogo", "Maquina")
    Insumo = apps.get_model("catalogo", "Insumo")
    if not Familia.objects.exists():
        return  # base nueva: lo carga «sembrar»
    for mes, ml in enumerate(VENTAS_2025, 1):
        VentaMensual.objects.get_or_create(anio=2025, mes=mes, defaults={"ml": Decimal(ml), "origen": "registro_2025"})
    if not CapacidadPlanta.objects.exists():
        CapacidadPlanta.objects.create(corridas_dia_planta=None, corridas_dia_viguetera=3, corridas_dia_extrusora=3,
                                       vigente_desde=date(2025, 1, 1),
                                       observacion="Tres corridas diarias por máquina (Tabla 5.3). Pendiente confirmar el límite de planta.")
    for codigo, minimo in MINIMOS.items():
        Familia.objects.filter(codigo=codigo).update(minimo_tecnico_m=Decimal(minimo))
    Maquina.objects.filter(tipo="extrusora").update(corridas_max_dia=3)
    for codigo, (lote, almacen, umbral, anual) in INSUMOS.items():
        ins = Insumo.objects.filter(codigo=codigo).first()
        if not ins:
            continue
        if lote and ins.lote_adoptado is None:
            ins.lote_adoptado = Decimal(lote)
        if almacen and ins.capacidad_almacen is None:
            ins.capacidad_almacen = Decimal(almacen)
        if umbral and ins.umbral_gerencia is None:
            ins.umbral_gerencia = Decimal(umbral)
        if anual:
            ins.consumo_anual_estimado = Decimal(anual)
        ins.save()


class Migration(migrations.Migration):
    dependencies = [
        ("produccion", "0003_secuencia_cambio_regla"),
        ("catalogo", "0002_capacidadplanta_insumo_capacidad_almacen_and_more"),
    ]

    operations = [migrations.RunPython(cargar, migrations.RunPython.noop)]
