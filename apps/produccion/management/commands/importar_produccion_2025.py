"""
Importa el registro de producción 2025 (hoja PRODUCCIÓN desde la fila 11 y
hoja Resistencias desde la fila 7) como corridas históricas cerradas.

Sirve como prueba de aceptación: el sistema debe reproducir 468 registros
(455 corridas), 834.887,7 ml, 11.300,9 m de remanente (1,34 %), 83 cambios de
máquina (mínimo 33) y 76 de molde (mínimo 32, sin las 13 pistas combinadas).

Uso:  python manage.py importar_produccion_2025 [ruta_al_xlsm]
"""
import re
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.catalogo.models import Pista, Producto
from apps.produccion import servicios
from apps.produccion.models import Corrida, Ensayo, PiezaCorrida

ORIGEN = "historico_2025"
# Columnas (índice 0) de la hoja PRODUCCIÓN
C_NUM, C_FECHA, C_FAMILIA, C_TIPO, C_PISTA, C_COMB = 1, 2, 5, 6, 7, 8
C_MEDIDAS = range(10, 50, 2)  # pares medida/unidades de la 10 a la 49
# A = 51 ml sin observación · B = 52 merma por hilera · C = 54 merma total · D = 55 merma en producto observado
# E = 56 metros recuperados del observado · 57 = D + E · 58 = A + E (ml efectivos) · 59 = (A+C+D+E)/hileras · 60 = pista
C_REM_HILERA, C_HILERAS, C_REM_TOTAL, C_OBS_NO_RECUPERADO, C_ML, C_LONG_CALCULADA, C_PISTA_NOMINAL = 52, 53, 54, 55, 58, 59, 60


def codigo_producto(tipo):
    """'VP 1' → 'VP1'; 'LH 16/60 - 2' → 'LH 16/60'; 'PM 14/15 - 1' → 'PMR1'; 'LAM 6/29' → 'LAM'."""
    tipo = re.sub(r"\s*-\s*\d+$", "", str(tipo).strip())
    if tipo.startswith("VP"):
        return tipo.replace(" ", "")
    if tipo.startswith("PM"):
        return "PMR1"
    if tipo.startswith("LAM"):
        return "LAM"
    return tipo


def dec(v, nd=2):
    return Decimal(str(round(float(v or 0), nd)))


class Command(BaseCommand):
    help = "Importa 2025_Producción.xlsm como corridas históricas (prueba de aceptación)."

    def add_arguments(self, parser):
        parser.add_argument("ruta", nargs="?", default=str(Path(settings.BASE_DIR) / "datos" / "2025_Produccion.xlsm"))

    @transaction.atomic
    def handle(self, ruta, **opts):
        import openpyxl

        if not Path(ruta).exists():
            raise CommandError(f"No se encontró el archivo {ruta}.")
        libro = openpyxl.load_workbook(ruta, data_only=True, read_only=True)
        productos = {p.codigo: p for p in Producto.objects.select_related("familia__maquina", "molde")}
        pistas = {p.numero: p for p in Pista.objects.all()}
        if not productos or not pistas:
            raise CommandError("Cargue primero el catálogo (python manage.py sembrar).")

        Ensayo.objects.filter(corrida__origen=ORIGEN).delete()
        PiezaCorrida.objects.filter(corrida__origen=ORIGEN).delete()
        Corrida.objects.filter(origen=ORIGEN).delete()

        creadas, descartadas, piezas = [], 0, []
        for i, fila in enumerate(libro["PRODUCCIÓN"].iter_rows(min_row=11, values_only=True)):
            if fila[C_FECHA] is None and fila[C_PISTA] is None:
                continue
            fecha = fila[C_FECHA]
            if not hasattr(fecha, "year") or fecha.year != 2025:
                descartadas += 1  # fecha corrupta (p. ej. 1900-02-20): hallazgo de la doble captura
                continue
            cod = codigo_producto(fila[C_TIPO])
            if cod not in productos:
                raise CommandError(f"Fila {i + 11}: producto desconocido «{fila[C_TIPO]}».")
            producto = productos[cod]
            num_pista = int(str(fila[C_PISTA]).replace("Pista", "").strip())
            combinada = str(fila[C_COMB] or "").strip().upper() == "SI"
            c = Corrida(
                codigo=f"H25-{str(fila[C_NUM]).replace(' ', '')}", fecha=fecha.date(), orden=i,
                pista=pistas[num_pista], producto=producto, maquina=producto.familia.maquina, molde=producto.molde,
                hileras=int(fila[C_HILERAS] or producto.hileras), longitud_pista_m=dec(fila[C_PISTA_NOMINAL] or pistas[num_pista].longitud_m),
                grupo_combinado=f"{fecha:%y%m%d}-P{num_pista}" if combinada else "", estado=Corrida.CERRADA,
                remanente_por_hilera_m=dec(fila[C_REM_HILERA]) if fila[C_REM_HILERA] is not None else None,
                remanente_total_m=dec(fila[C_REM_TOTAL]), ml_efectivos=dec(fila[C_ML]), ml_observados=dec(fila[C_OBS_NO_RECUPERADO]),  # E ya está en los ml efectivos
                origen=ORIGEN, observacion="Registro de producción 2025 (Excel)",
            )
            creadas.append(c)
            for col in C_MEDIDAS:
                medida, unidades = fila[col], fila[col + 1]
                if isinstance(medida, (int, float)) and isinstance(unidades, (int, float)) and unidades > 0:
                    piezas.append((len(creadas) - 1, dec(medida), int(unidades)))
        Corrida.objects.bulk_create(creadas, batch_size=200)
        PiezaCorrida.objects.bulk_create([
            PiezaCorrida(corrida=creadas[k], longitud_m=m, cantidad_plan=u, cantidad_real=u,
                         piezas_por_hilera=u // creadas[k].hileras if u % creadas[k].hileras == 0 else 0)
            for k, m, u in piezas], batch_size=500)

        # Ensayos de resistencia: se vinculan por fecha, tipo de producto y pista
        indice = {}
        for c in creadas:
            indice.setdefault((c.fecha, c.producto.codigo, c.pista.numero), []).append(c)
        ensayos, sin_vinculo = [], 0
        from datetime import timedelta

        for fila in libro["Resistencias"].iter_rows(min_row=7, values_only=True):
            fecha = fila[2]
            if not hasattr(fecha, "year") or fecha.year != 2025 or fila[6] is None:
                continue
            clave = (fecha.date(), codigo_producto(fila[6]), int(str(fila[7]).replace("Pista", "").strip()))
            candidatas = indice.get(clave)
            if not candidatas:
                sin_vinculo += 1
                continue
            corrida = candidatas.pop(0) if len(candidatas) > 1 else candidatas[0]
            for col, edad, dias in ((11, "24h", 1), (13, "7d", 7), (15, "28d", 28)):
                v = fila[col]
                if isinstance(v, (int, float)) and v > 0:
                    ensayos.append(Ensayo(corrida=corrida, edad=edad, fecha=fecha.date() + timedelta(days=dias), resistencia_mpa=dec(v)))
        Ensayo.objects.bulk_create(ensayos, batch_size=500)

        qs = Corrida.objects.filter(origen=ORIGEN)
        ml = sum(c.ml_efectivos for c in creadas)
        rem = sum(c.remanente_total_m for c in creadas)
        corridas = len({c.grupo_combinado or f"id{k}" for k, c in enumerate(creadas)})
        cam = servicios.analisis_cambios(2025)
        self.stdout.write(self.style.SUCCESS(
            f"Importados {qs.count()} registros ({corridas} corridas) · {descartadas} fila(s) descartada(s) por fecha inválida.\n"
            f"  ml efectivos: {ml:,.1f} · remanente: {rem:,.1f} m ({100 * rem / (ml + rem):.2f} %)\n"
            f"  cambios de máquina: {cam['maquina']['reales']} (mínimo {cam['maquina']['minimos']}) · "
            f"cambios de molde: {cam['molde']['reales']} (mínimo {cam['molde']['minimos']}, "
            f"{cam['molde']['combinadas_excluidas']} pistas combinadas excluidas)\n"
            f"  ensayos: {len(ensayos)} resultados de {len(ensayos) and len({e.corrida_id for e in ensayos})} corridas · "
            f"{sin_vinculo} fila(s) sin corrida asociada"
        ))
