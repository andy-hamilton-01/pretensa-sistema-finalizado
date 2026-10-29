"""Prueba 2: combinación de longitudes (problema de corte unidimensional)."""
import random

from django.test import SimpleTestCase

from apps.optimizacion import corte

P96 = [(4.50, 2), (4.33, 26), (4.25, 12), (4.01, 13), (3.93, 7), (3.46, 2), (2.90, 1)]


def demandas(lista):
    return [corte.Demanda(l, n) for l, n in lista]


class CorteTest(SimpleTestCase):
    def test_p96_no_peor_que_ffd_y_nunca_negativo(self):
        optimo, ffd = corte.comparar(demandas(P96), 165, 2, 4.00)
        self.assertLessEqual(optimo.remanente_max_hilera_m, ffd.remanente_max_hilera_m)
        self.assertLessEqual(optimo.remanente_total_m, ffd.remanente_total_m)
        for c in optimo.corridas + ffd.corridas:
            self.assertGreaterEqual(c.remanente_por_hilera_m, 0)
            self.assertGreaterEqual(c.remanente_por_hilera_m, 4.00)  # nunca bajo el mínimo técnico
        # La demanda queda cubierta (con el redondeo a 2 hileras)
        producidas = {}
        for c in optimo.corridas:
            for f in c.filas():
                producidas[f["longitud"]] = producidas.get(f["longitud"], 0) + f["total"]
        for longitud, piezas in P96:
            self.assertGreaterEqual(producidas[longitud], piezas)
        self.assertEqual(optimo.numero_corridas, 1)
        # 262,04 ml pedidos + 3 piezas de más por el redondeo a 2 hileras (4,01 + 3,93 + 2,90) = 272,88 ml
        self.assertAlmostEqual(optimo.ml_producidos, 272.88, places=2)
        self.assertEqual(optimo.excedente_a_stock, {4.01: 1, 3.93: 1, 2.9: 1})

    def test_relleno_reduce_el_remanente(self):
        sin = corte.resolver(demandas(P96), 165, 2, 4.00)
        con = corte.resolver(demandas(P96), 165, 2, 4.00, relleno_m=[2.5, 3.0, 3.5, 4.0])
        self.assertLess(con.remanente_total_m, sin.remanente_total_m)
        self.assertGreaterEqual(con.corridas[0].remanente_por_hilera_m, 4.00)
        self.assertLess(con.evitable_total_m, 0.5)

    def test_varias_corridas_optimo_no_peor_que_ffd(self):
        rnd = random.Random(7)
        for _ in range(5):
            lista = [(rnd.choice([2.5, 3.0, 3.5, 3.8, 4.2, 4.4, 4.7, 5.0, 5.2, 6.0]), rnd.randint(14, 280)) for _ in range(8)]
            optimo, ffd = corte.comparar(demandas(lista), 165, 14, 1.60)
            self.assertLessEqual(optimo.numero_corridas, ffd.numero_corridas)
            self.assertLessEqual(optimo.remanente_total_m, ffd.remanente_total_m + 1e-6)

    def test_caso_donde_gilmore_gomory_gana(self):
        # Barra útil 10: piezas de 4 y 3 → FFD usa 3 barras, el óptimo usa 2 (4+3+3 y 4+3+3)
        lista = [(4, 2), (3, 4)]
        optimo, ffd = corte.comparar(demandas(lista), 10, 1, 0)
        self.assertEqual(ffd.numero_corridas, 3)
        self.assertEqual(optimo.numero_corridas, 2)

    def test_pieza_mas_larga_que_la_hilera(self):
        with self.assertRaises(ValueError):
            corte.resolver(demandas([(170, 1)]), 165, 1, 1.6)

    def test_heuristica_sin_solver(self):
        r = corte.resolver(demandas(P96), 165, 2, 4.0, metodo="bfd")
        self.assertEqual(r.numero_corridas, 1)
        self.assertIn("BFD", r.metodo)
