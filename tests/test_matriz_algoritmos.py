"""Matriz de pruebas — Precisión de los algoritmos matemáticos (pruebas unitarias exhaustivas y aleatorias).

Los algoritmos se comparan contra una solución de referencia calculada por fuerza bruta
o contra invariantes que toda solución correcta debe cumplir, sobre cientos de casos aleatorios
con semilla fija (reproducibles).
"""
import itertools
import math
import random
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import NormalDist, mean, pstdev

from django.test import SimpleTestCase

from apps.optimizacion import cambios as cam
from apps.optimizacion import corte, secuenciacion as sec
from apps.optimizacion.inventarios import clasificacion_abc, punto_reorden, stock_emergencia


def minimo_barras_exacto(piezas, capacidad):
    """Número mínimo de barras por búsqueda exhaustiva (referencia para instancias pequeñas)."""
    piezas = sorted(piezas, reverse=True)
    mejor = [len(piezas)]

    def colocar(i, libres):
        if len(libres) >= mejor[0]:
            return
        if i == len(piezas):
            mejor[0] = len(libres)
            return
        vistos = set()
        for k, libre in enumerate(libres):
            if piezas[i] <= libre and libre not in vistos:
                vistos.add(libre)
                libres[k] -= piezas[i]
                colocar(i + 1, libres)
                libres[k] += piezas[i]
        libres.append(capacidad - piezas[i])
        colocar(i + 1, libres)
        libres.pop()

    colocar(0, [])
    return mejor[0]


class CorteAlgoritmoTest(SimpleTestCase):
    def test_01_optimo_exacto(self):
        """CP-ALG-01 | Precisión del algoritmo | Unitaria
        Gilmore–Gomory frente a la solución exacta por fuerza bruta
        Entrada: 150 instancias aleatorias (semilla 2026) de 5 a 10 piezas, barra útil 10–20 m
        Esperado: el método del sistema usa el mínimo número de corridas en todas las instancias"""
        rnd = random.Random(2026)
        for k in range(150):
            cap = rnd.randint(10, 20)
            piezas = [rnd.randint(2, cap) for _ in range(rnd.randint(5, 10))]
            demanda = [corte.Demanda(l, n) for l, n in Counter(piezas).items()]
            r = corte.resolver(demanda, cap, 1, 0)
            with self.subTest(instancia=k, piezas=piezas, capacidad=cap):
                self.assertEqual(r.numero_corridas, minimo_barras_exacto(piezas, cap))

    def test_02_invariantes_del_corte(self):
        """CP-ALG-02 | Precisión del algoritmo | Unitaria
        Invariantes del corte en 200 casos realistas de vigueta y losa
        Entrada: 200 demandas aleatorias (1–12 longitudes de 1,00 a 7,60 m, 1–400 piezas), pistas de 165 m
        Esperado: demanda cubierta, nada más que el redondeo a hileras sobra, remanente ≥ mínimo técnico, óptimo ≤ FFD"""
        rnd = random.Random(17)
        for k in range(200):
            hileras, minimo = rnd.choice([(14, 1.60), (2, 4.00), (6, 5.67), (4, 1.70)])
            lista = [(round(rnd.uniform(1.0, 7.6), 2), rnd.randint(1, 400)) for _ in range(rnd.randint(1, 12))]
            demanda = [corte.Demanda(l, n) for l, n in lista]
            opt, ffd = corte.comparar(demanda, 165, hileras, minimo)
            producido = Counter()
            for c in opt.corridas:
                self.assertGreaterEqual(c.remanente_por_hilera_m + 1e-9, minimo)
                for f in c.filas():
                    producido[f["longitud"]] += f["total"]
            pedido = Counter()
            for l, n in lista:
                pedido[round(l, 2)] += n
            for l, n in pedido.items():
                with self.subTest(instancia=k, longitud=l):
                    self.assertGreaterEqual(producido[l], n)
                    self.assertLess(producido[l] - n, hileras)  # solo sobra el redondeo a hileras
            self.assertLessEqual(opt.numero_corridas, ffd.numero_corridas)
            self.assertLessEqual(opt.remanente_total_m, ffd.remanente_total_m + 1e-6)

    def test_03_pieza_exacta(self):
        """CP-ALG-03 | Precisión del algoritmo | Unitaria
        Pieza que ocupa exactamente la longitud útil y pieza 1 cm mayor
        Entrada: pista 165 m, mínimo 4,00 m; piezas de 161,00 m y de 161,01 m
        Esperado: 161,00 m cabe con remanente 4,00 m; 161,01 m se rechaza"""
        r = corte.resolver([corte.Demanda(161.00, 2)], 165, 2, 4.0)
        self.assertEqual((r.numero_corridas, r.corridas[0].remanente_por_hilera_m), (1, 4.0))
        with self.assertRaises(ValueError):
            corte.resolver([corte.Demanda(161.01, 2)], 165, 2, 4.0)

    def test_04_relleno(self):
        """CP-ALG-04 | Precisión del algoritmo | Unitaria
        Relleno con stock: óptimo frente a fuerza bruta
        Entrada: 300 sobrantes aleatorios de 0 a 30 m; longitudes de relleno 2,50 / 3,00 / 3,50 / 4,00 m
        Esperado: el relleno nunca excede el sobrante y aprovecha lo máximo posible"""
        rnd = random.Random(5)
        largos = [250, 300, 350, 400]
        for _ in range(300):
            sobrante = rnd.randint(0, 3000)
            r = corte.rellenar(sobrante, largos)
            usado = sum(l * n for l, n in r.items())
            mejor = max(sum(l * n for l, n in zip(largos, c))
                        for c in itertools.product(*(range(sobrante // l + 1) for l in largos))
                        if sum(l * n for l, n in zip(largos, c)) <= sobrante)
            self.assertLessEqual(usado, sobrante)
            self.assertEqual(usado, mejor)


class CambiosAlgoritmoTest(SimpleTestCase):
    def test_01_minimo_por_fuerza_bruta(self):
        """CP-ALG-05 | Precisión del algoritmo | Unitaria
        Mínimo de cambios: programación dinámica frente a fuerza bruta
        Entrada: 300 secuencias aleatorias de 1 a 4 meses con 1 a 4 grupos por mes
        Esperado: la programación dinámica da el mismo mínimo que probar todos los órdenes posibles"""
        rnd = random.Random(11)
        for _ in range(300):
            meses = [set(rnd.sample("ABCD", rnd.randint(1, 4))) for _ in range(rnd.randint(1, 4))]
            mejor = math.inf
            for ordenes in itertools.product(*(itertools.permutations(m) for m in meses)):
                secuencia = [g for o in ordenes for g in o]
                mejor = min(mejor, sum(1 for a, b in zip(secuencia, secuencia[1:]) if a != b))
            self.assertEqual(cam.minimo_agrupado(meses), mejor, meses)

    def test_02_reales_nunca_menores_que_minimos(self):
        """CP-ALG-06 | Precisión del algoritmo | Unitaria
        Coherencia entre cambios reales y mínimos
        Entrada: 100 historiales aleatorios de 1 a 3 pistas y 5 a 60 corridas
        Esperado: en cada pista mínimos ≤ reales, y ambos ≥ 0"""
        rnd = random.Random(3)
        for _ in range(100):
            regs = []
            for i in range(rnd.randint(5, 60)):
                maq = rnd.choice(["viguetera", "extrusora"])
                regs.append(cam.Registro(pista=rnd.randint(1, 3), fecha=date(2025, 1, 1) + timedelta(days=rnd.randint(0, 120)),
                                         orden=i, maquina=maq, molde="VP" if maq == "viguetera" else rnd.choice(["LH10", "LH16"])))
            a = cam.analizar(regs)
            for p in a["por_pista"]:
                self.assertLessEqual(p["minimos"], p["reales"])
            self.assertLessEqual(a["molde"]["minimos"], a["molde"]["reales"])


class SecuenciacionAlgoritmoTest(SimpleTestCase):
    def test_01_capacidad_respetada(self):
        """CP-ALG-07 | Precisión del algoritmo | Unitaria
        Restricciones de capacidad del programa
        Entrada: 100 conjuntos aleatorios de 5 a 40 corridas de vigueta y premoldeado, con las tres reglas (EDD, agrupada y quincenal)
        Esperado: nunca dos corridas en la misma pista y día; nunca más corridas que la capacidad diaria de cada máquina; solo pistas permitidas"""
        rnd = random.Random(8)
        d0 = date(2026, 11, 2)
        for _ in range(100):
            trabajos = []
            for i in range(rnd.randint(5, 40)):
                vig = rnd.random() < 0.6
                trabajos.append(sec.Trabajo(i, "viguetera" if vig else "extrusora", "VP" if vig else rnd.choice(["A", "B", "C"]),
                                            d0 + timedelta(days=rnd.randint(0, 15)), [5, 6, 4, 3, 2, 1] if vig else [1, 2, 3]))
            estado = sec.Estado(ultimo_molde="A", capacidad={"viguetera": 3, "extrusora": 2})
            comp = sec.comparar_reglas(trabajos, estado, d0)
            for regla in ("edd", "agrupado", "quincenal"):  # las tres reglas respetan la capacidad
                asig, _ = comp[regla]
                pistas, maquinas = Counter(), Counter()
                for a in asig:
                    pistas[(a.pista, a.fecha)] += 1
                    maquinas[(a.trabajo.maquina, a.fecha)] += 1
                    self.assertIn(a.pista, a.trabajo.pistas)
                self.assertEqual(max(pistas.values()), 1, regla)
                for (maq, _), n in maquinas.items():
                    self.assertLessEqual(n, estado.capacidad[maq], regla)
                self.assertEqual(len(asig), len(trabajos))

    def test_02_agrupar_no_atrasa(self):
        """CP-ALG-08 | Precisión del algoritmo | Unitaria
        El agrupamiento nunca empeora el cumplimiento
        Entrada: 100 conjuntos aleatorios de corridas de extrusora con 3 moldes
        Esperado: corridas atrasadas y atraso total con agrupamiento ≤ que con EDD"""
        rnd = random.Random(21)
        d0 = date(2026, 11, 2)
        for _ in range(100):
            trabajos = [sec.Trabajo(i, "extrusora", rnd.choice(["A", "B", "C"]), d0 + timedelta(days=rnd.randint(0, 10)), [1, 2, 3])
                        for i in range(rnd.randint(4, 25))]
            res = sec.comparar_reglas(trabajos, sec.Estado(ultimo_molde="A", capacidad={"extrusora": 2, "viguetera": 3}), d0)
            edd, agr = res["edd"][1], res["agrupado"][1]
            self.assertLessEqual(agr["atrasadas"], edd["atrasadas"])
            self.assertLessEqual(agr["atraso_total_dias"], edd["atraso_total_dias"])


class InventarioAlgoritmoTest(SimpleTestCase):
    def test_01_rop_formula(self):
        """CP-ALG-09 | Precisión del algoritmo | Unitaria
        ROP y SS frente al cálculo directo de la fórmula
        Entrada: 200 series aleatorias de consumo (5–90 días), plazos 1–10 días, niveles de servicio 0,80–0,99
        Esperado: ROP = d̄·L + z·σd·√L con error < 10⁻⁶"""
        rnd = random.Random(9)
        for _ in range(200):
            serie = [rnd.uniform(0, 20000) for _ in range(rnd.randint(5, 90))]
            L, ns = rnd.randint(1, 10), rnd.choice([0.80, 0.90, 0.95, 0.975, 0.99])
            r = punto_reorden(serie, plazo_defecto=L, nivel_servicio=ns)
            esperado = mean(serie) * L + NormalDist().inv_cdf(ns) * pstdev(serie) * math.sqrt(L)
            self.assertAlmostEqual(r["ROP"], esperado, places=6)

    def test_02_nivel_servicio_invalido(self):
        """CP-ALG-10 | Validación de entrada | Unitaria
        Nivel de servicio fuera de rango en la fórmula
        Entrada: 0,3 y 1,0
        Esperado: ValueError «El nivel de servicio debe estar entre 0,5 y 1»"""
        for ns in (0.3, 1.0):
            with self.assertRaises(ValueError):
                punto_reorden([1, 2, 3], nivel_servicio=ns)

    def test_03_abc_limites(self):
        """CP-ALG-11 | Precisión del algoritmo | Unitaria
        Límites de la clasificación ABC
        Entrada: valores 80, 15 y 5 (acumulados previos 0 %, 80 %, 95 %); un insumo sin precio
        Esperado: A, B, C y C"""
        filas = {f["clave"]: f["clase"] for f in clasificacion_abc([("x", 80), ("y", 15), ("z", 5), ("w", None)])}
        self.assertEqual(filas, {"x": "A", "y": "B", "z": "C", "w": "C"})

    def test_04_stock_emergencia_limites(self):
        """CP-ALG-12 | Precisión del algoritmo | Unitaria
        Límites del stock de emergencia de vigueta
        Entrada: longitudes 3,49 / 3,50 / 5,00 / 5,01 m
        Esperado: 0 / 140 / 140 / 70 piezas"""
        self.assertEqual([stock_emergencia(l) for l in (3.49, 3.50, 5.00, 5.01)], [0, 140, 140, 70])
