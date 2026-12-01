"""Pruebas con los datos reales de la empresa: registro de producción 2025 (468 registros)."""
from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.core.management import call_command

from apps.optimizacion import corte
from apps.produccion import servicios as prod
from apps.produccion.models import Corrida, Ensayo

from .base import BaseTest

EXCEL = Path(settings.BASE_DIR) / "datos" / "2025_Produccion.xlsm"


@skipUnless(EXCEL.exists(), "Falta datos/2025_Produccion.xlsm")
class DatosReales2025Test(BaseTest):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        call_command("importar_produccion_2025", str(EXCEL), stdout=StringIO())
        cls.qs = Corrida.objects.filter(origen="historico_2025")

    def test_01_reimportacion_idempotente(self):
        """CP-REAL-01 | Integridad de datos | Integración
        Reimportar el Excel no duplica registros
        Entrada: importar_produccion_2025 ejecutado dos veces
        Esperado: siguen siendo 468 registros, sin duplicar piezas ni ensayos"""
        piezas, ensayos = sum(c.piezas.count() for c in self.qs), Ensayo.objects.count()
        call_command("importar_produccion_2025", str(EXCEL), stdout=StringIO())
        qs = Corrida.objects.filter(origen="historico_2025")
        self.assertEqual(qs.count(), 468)
        self.assertEqual(sum(c.piezas.count() for c in qs), piezas)
        self.assertEqual(Ensayo.objects.count(), ensayos)

    def test_02_tipos_y_rangos(self):
        """CP-REAL-02 | Validación de entrada | Integración
        Tipos y rangos de los 468 registros importados
        Entrada: registro de producción 2025
        Esperado: todas las fechas en 2025, pistas 1–7, hileras 2–14, ml y remanentes ≥ 0, longitudes de pieza 0,5–10 m"""
        for c in self.qs.prefetch_related("piezas"):
            self.assertEqual(c.fecha.year, 2025)
            self.assertIn(c.pista.numero, range(1, 8))
            self.assertIn(c.hileras, range(2, 15))
            self.assertGreaterEqual(c.ml_efectivos, 0)
            self.assertGreaterEqual(c.remanente_total_m, 0)
            for p in c.piezas.all():
                self.assertTrue(Decimal("0.5") <= p.longitud_m <= Decimal("10"), (c.codigo, p.longitud_m))

    def test_03_cifras_de_aceptacion(self):
        """CP-REAL-03 | Precisión del algoritmo | Integración
        Cifras del diagnóstico reproducidas por el sistema
        Entrada: registro 2025 importado
        Esperado: 834.887,7 ml; 11.300,9 m (1,34 %); 2.137,7 m evitables con los mínimos técnicos de la Tabla 4.3
        (1,70; 3,75; 1,70; 5,67 y 6,50 m); cambios 83/33 y 76/32; 97 h evitables"""
        ml = sum(c.ml_efectivos for c in self.qs)
        rem = sum(c.remanente_total_m for c in self.qs)
        # El diagnóstico publica las cifras con un decimal: 834.887,73 → 834.887,7 y 11.300,92 → 11.300,9
        self.assertEqual((round(ml, 1), round(rem, 1)), (Decimal("834887.7"), Decimal("11300.9")))
        self.assertAlmostEqual(float(sum(c.remanente_evitable_m for c in self.qs)), 2137.7, places=1)
        a = prod.analisis_cambios(2025)
        self.assertEqual((a["maquina"]["reales"], a["maquina"]["minimos"], a["molde"]["reales"], a["molde"]["minimos"]), (83, 33, 76, 32))
        self.assertEqual(a["horas_evitables"], 97.0)

    def test_04_optimizador_sobre_corridas_reales(self):
        """CP-REAL-04 | Precisión del algoritmo | Integración
        El optimizador frente a los patrones reales de 2025
        Entrada: cada corrida real de un solo producto, con sus piezas como demanda (sin relleno)
        Esperado: el optimizador las corta en 1 corrida con remanente igual o menor que el real cuando el real respeta el mínimo técnico"""
        evaluadas = 0
        for c in self.qs.filter(grupo_combinado="").select_related("producto__familia").prefetch_related("piezas"):
            piezas = [(float(p.longitud_m), p.cantidad_real) for p in c.piezas.all() if p.cantidad_real]
            if not piezas or any(n % c.hileras for _, n in piezas):
                continue
            usado = sum(l * n for l, n in piezas) / c.hileras
            real = float(c.longitud_pista_m) - usado
            minimo = float(c.producto.familia.minimo_tecnico_m)
            if real < minimo:
                continue
            r = corte.resolver([corte.Demanda(l, n) for l, n in piezas], float(c.longitud_pista_m), c.hileras, minimo, metodo="ffd")
            evaluadas += 1
            with self.subTest(corrida=c.codigo):
                self.assertEqual(r.numero_corridas, 1)
                self.assertLessEqual(r.corridas[0].remanente_por_hilera_m, round(real, 2) + 0.01)
        self.assertEqual(evaluadas, 218)  # corridas reales de un solo producto, múltiplos de hileras y sobre el mínimo

    def test_05_consistencia_por_hilera(self):
        """CP-REAL-05 | Integridad de datos | Integración
        Consistencia física del registro 2025, por hilera y con tolerancia de 0,01 m
        Entrada: (ml efectivos + remanente total + observado no recuperado) / hileras frente a la longitud de pista
        Esperado: 439 exactos, 1 que excede (n.º 88, +0,375 m) y 28 que no llegan (26 combinadas; 342 y 371 no)"""
        tol = Decimal("0.01")
        exactos, sobre, bajo = [], [], []
        for c in self.qs:
            dif = (c.ml_efectivos + c.remanente_total_m + c.ml_observados) / c.hileras - c.longitud_pista_m
            (sobre if dif > tol else bajo if dif < -tol else exactos).append((c, dif))
        self.assertEqual(len(exactos), 439)
        self.assertEqual([(c.codigo, round(d, 3)) for c, d in sobre], [("H25-88", Decimal("0.375"))])
        self.assertEqual(len(bajo), 28)
        self.assertEqual(sum(1 for c, _ in bajo if c.grupo_combinado), 26)
        self.assertEqual(sorted(c.codigo for c, _ in bajo if not c.grupo_combinado), ["H25-342", "H25-371"])
