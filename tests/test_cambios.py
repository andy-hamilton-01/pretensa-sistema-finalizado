"""Prueba 6: conteo de cambios de máquina y de molde (reales y mínimos)."""
from datetime import date
from io import StringIO
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase

from apps.optimizacion.cambios import Registro, analizar, minimo_agrupado
from apps.optimizacion import secuenciacion as sec
from apps.produccion import servicios as prod
from apps.produccion.models import Corrida

from .base import BaseTest

EXCEL = Path(settings.BASE_DIR) / "datos" / "2025_Produccion.xlsm"


def r(pista, dia, maq, molde, orden=0, comb="", mes=1):
    return Registro(pista=pista, fecha=date(2025, mes, dia), orden=orden, maquina=maq, molde=molde, combinada=comb)


class CambiosEjemploTest(SimpleTestCase):
    def test_secuencia_de_ejemplo(self):
        V, E = "viguetera", "extrusora"
        regs = [
            # Pista 1 en enero: V E V E  → 3 cambios reales; mínimo agrupando = 1
            r(1, 2, V, "VP"), r(1, 3, E, "LH 16/60"), r(1, 4, V, "VP"), r(1, 5, E, "LH 10/60"),
            # Pista 1 en febrero: E V → la E del 1/2 sigue a la E del 5/1 (sin cambio) y luego E→V (1 cambio)
            r(1, 1, E, "LH 10/60", mes=2), r(1, 2, V, "VP", mes=2),
            # Pista 2: solo viguetas → 0
            r(2, 2, V, "VP"), r(2, 3, V, "VP"),
            # Pista 3: pista combinada de dos espesores el 6/1 (no cuenta como cambio de molde)
            r(3, 6, E, "LH 16/60", orden=1, comb="X"), r(3, 6, E, "LH 13/60", orden=2, comb="X"),
        ]
        a = analizar(regs)
        p1 = [p for p in a["por_pista"] if p["pista"] == 1][0]
        self.assertEqual(p1["reales"], 4)        # V→E→V→E | E→V
        self.assertEqual(p1["minimos"], 2)       # enero {V,E}: 1; febrero {E,V}: 1 (arranca con E, que cerró enero)
        self.assertEqual(a["maquina"]["reales"], 4)   # pistas 2 y 3 no cambian de máquina
        # Extrusora: LH16 (3/1) → LH10 (5/1) → LH16 (6/1, comb X) → LH13 (6/1, misma combinada) → LH10 (1/2)
        self.assertEqual(a["molde"]["reales"], 3)
        self.assertEqual(a["molde"]["combinadas_excluidas"], 1)

    def test_minimo_por_programacion_dinamica(self):
        # Enero {A, B}, febrero {B, C}: lo óptimo es terminar enero en B → 1 + 1 = 2
        self.assertEqual(minimo_agrupado([{"A", "B"}, {"B", "C"}]), 2)
        self.assertEqual(minimo_agrupado([{"A"}, {"A"}, {"B"}]), 1)

    def test_secuenciacion_agrupa_sin_atrasar(self):
        d0 = date(2026, 11, 2)
        trab = [sec.Trabajo(i, "extrusora", m, d0.replace(day=d), [1, 2, 3]) for i, (m, d) in
                enumerate([("A", 10), ("B", 11), ("A", 12), ("B", 13)])]
        est = sec.Estado(ultimo_molde="A", capacidad={"extrusora": 1, "viguetera": 3})
        res = sec.comparar_reglas(trab, est, d0)
        self.assertEqual(res["edd"][1]["cambios_molde"], 3)       # A B A B
        self.assertEqual(res["agrupado"][1]["cambios_molde"], 1)  # A A B B
        self.assertEqual(res["agrupado"][1]["atrasadas"], 0)


class CambiosSistemaTest(BaseTest):
    def test_cambios_desde_corridas_registradas(self):
        hoy = self.hoy
        for d, (prod_, pista) in enumerate([("VP1", 1), ("LH 16/60", 1), ("VP1", 1), ("LH 10/60", 2)]):
            self.corrida(prod_, pista, fecha=self.dias(d), piezas=((3.0, 1),))
        a = prod.analisis_cambios()
        self.assertEqual(a["maquina"]["reales"], 2)
        self.assertEqual(a["molde"]["reales"], 1)


@skipUnless(EXCEL.exists(), "Falta datos/2025_Produccion.xlsm")
class AceptacionExcel2025Test(BaseTest):
    def test_reproduce_el_registro_2025(self):
        call_command("importar_produccion_2025", str(EXCEL), stdout=StringIO())
        qs = Corrida.objects.filter(origen="historico_2025")
        self.assertEqual(qs.count(), 468)
        corridas = qs.filter(grupo_combinado="").count() + qs.exclude(grupo_combinado="").values("grupo_combinado").distinct().count()
        self.assertEqual(corridas, 455)
        ml = sum(c.ml_efectivos for c in qs)
        rem = sum(c.remanente_total_m for c in qs)
        self.assertAlmostEqual(float(ml), 834887.7, places=1)
        self.assertAlmostEqual(float(rem), 11300.9, places=1)
        self.assertAlmostEqual(float(100 * rem / (ml + rem)), 1.34, places=2)
        a = prod.analisis_cambios(2025)
        self.assertEqual((a["maquina"]["reales"], a["maquina"]["minimos"]), (83, 33))
        self.assertEqual((a["molde"]["reales"], a["molde"]["minimos"]), (76, 32))
        self.assertEqual(a["molde"]["combinadas_excluidas"], 13)
        self.assertAlmostEqual(a["horas_evitables"], 97.0)
        evitable = sum(c.remanente_evitable_m for c in qs)
        self.assertAlmostEqual(float(evitable), 2137.7, places=1)  # mínimos técnicos de la Tabla 4.3 (1,70; 3,75; 1,70; 5,67; 6,50)
