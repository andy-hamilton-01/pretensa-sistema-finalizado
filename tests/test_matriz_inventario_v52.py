"""Matriz de pruebas — Modelo de gestión de inventarios del Capítulo V (apartado 5.2.1.4).

Oráculos: Tablas 5.11 y 5.12 (cemento y acero de pretensado) y Cuadro 5.2 (política por clase).
Las tablas publican valores redondeados al kilogramo calculados con la demanda diaria redondeada
(8.845 y 1.429 kg); por eso se compara con una tolerancia de ±1 kg.
"""
from datetime import timedelta
from decimal import Decimal

from django.urls import reverse

from apps.catalogo.models import Parametro, Proveedor
from apps.inventario import servicios as inv
from apps.inventario.models import OrdenCompra
from apps.optimizacion import inventarios as calc

from .matriz import MatrizTest


class HU30ModeloClaseATest(MatrizTest):
    def test_01_tabla_5_11_cemento(self):
        """CP-HU30-01 | Precisión del algoritmo | Unitaria
        Oráculo Tabla 5.11: cemento
        Entrada: D = 2.768.535 kg; 313 días; plazo 1; 1; 5; S = 100 Bs; H = 15 % × 1,93; almacén 40 t; lote 27.660
        Esperado: L 1,67 ± 0,67; EOQ 43.734; SS 9.729; ROP 24.471; máximo 37.389; 100 pedidos al año"""
        m = calc.modelo_clase_a(2768535, 313, 1.93, 1, 1, 5, 100, 0.15, capacidad_almacen=40000, lote_fijado=27660)
        self.assertEqual((round(m["L"], 2), round(m["sigma_L"], 2)), (1.67, 0.67))
        self.assertEqual(round(m["d"]), 8845)
        self.assertEqual(round(m["H"], 2), 0.29)
        self.assertEqual(round(m["EOQ"]), 43734)
        self.assertAlmostEqual(m["SS"], 9729, delta=1)
        self.assertAlmostEqual(m["ROP"], 24471, delta=1)
        self.assertAlmostEqual(m["maximo"], 37389, delta=1)
        self.assertEqual(round(m["pedidos_anio"]), 100)
        self.assertFalse(m["excede_almacen"])

    def test_02_tabla_5_11_acero(self):
        """CP-HU30-02 | Precisión del algoritmo | Unitaria
        Oráculo Tabla 5.11: acero de pretensado
        Entrada: D = 447.262 kg; precio 11,94 Bs/kg; plazo 1; 1; 5; lote = lote económico
        Esperado: d 1.429; H 1,79; EOQ 7.067; SS 1.572; ROP 3.953; máximo 8.639; 63 pedidos al año"""
        m = calc.modelo_clase_a(447262, 313, 11.94, 1, 1, 5, 100, 0.15)
        self.assertEqual((round(m["d"]), round(m["H"], 2)), (1429, 1.79))
        self.assertEqual((round(m["EOQ"]), round(m["lote"])), (7067, 7067))
        for clave, valor in (("SS", 1572), ("ROP", 3953), ("maximo", 8639)):
            self.assertAlmostEqual(m[clave], valor, delta=1)
        self.assertEqual(round(m["pedidos_anio"]), 63)

    def test_03_tabla_5_12_sensibilidad(self):
        """CP-HU30-03 | Precisión del algoritmo | Unitaria
        Oráculo Tabla 5.12: sensibilidad del punto de reorden al plazo más probable
        Entrada: m = 1, 2 y 3 días hábiles; mínimo 1 y máximo 5; mismo stock de seguridad
        Esperado: cemento 24.471 / 30.368 / 36.265; acero 3.953 / 4.906 / 5.859"""
        esperado = {"cemento": (2768535, (24471, 30368, 36265)), "acero": (447262, (3953, 4906, 5859))}
        for nombre, (anual, rops) in esperado.items():
            for m, rop in zip((1, 2, 3), rops):
                with self.subTest(insumo=nombre, m=m):
                    r = calc.modelo_clase_a(anual, 313, 1, 1, m, 5)
                    self.assertAlmostEqual(r["ROP"], rop, delta=1)

    def test_04_politica_con_datos_sembrados(self):
        """CP-HU30-04 | Integridad de datos | Integración
        La política del sistema reproduce la Tabla 5.11 con el catálogo cargado
        Entrada: catálogo sembrado, sin consumo registrado ni corridas programadas
        Esperado: cemento clase A con SS 9.729, ROP 24.471, lote 27.660 (gerencia) y máximo 37.389; acero ROP 3.953"""
        inv.clasificar_abc(guardar=True)
        cem, ace = inv.politica_insumo(self.ins["CEM"]), inv.politica_insumo(self.ins["ACE"])
        self.assertEqual((cem["clase"], ace["clase"]), ("A", "A"))
        self.assertEqual(cem["origen_L"], "tres puntos (gerencia)")
        for clave, valor in (("SS", 9729), ("ROP", 24471), ("lote", 27660), ("maximo", 37389)):
            self.assertAlmostEqual(cem[clave], valor, delta=1)
        self.assertEqual(cem["origen_lote"], "fijado por la gerencia")
        for clave, valor in (("SS", 1572), ("ROP", 3953), ("lote", 7067)):
            self.assertAlmostEqual(ace[clave], valor, delta=1)

    def test_05_rop_con_consumo_programado(self):
        """CP-HU30-05 | Precisión del algoritmo | Integración
        El punto de reorden se ajusta al consumo que prevé el programa
        Entrada: dos corridas de VP2 programadas en los próximos 2 días hábiles
        Esperado: d = consumo programado / 2; ROP = d·L + 1,65·d·σL; la alerta usa saldo + pedido sin recibir"""
        inv.clasificar_abc(guardar=True)
        m = self.manana_habil()
        c1, c2 = self.corrida("VP2", 4, fecha=self.hoy), self.corrida("VP2", 5, fecha=m)
        from apps.produccion.servicios import consumo_de_corrida

        cemento = float(consumo_de_corrida(c1)[0][self.ins["CEM"]] + consumo_de_corrida(c2)[0][self.ins["CEM"]])
        p = inv.politica_insumo(self.ins["CEM"])
        d = cemento / 2
        self.assertAlmostEqual(p["d"], d, places=3)
        self.assertAlmostEqual(p["ROP"], d * 10 / 6 + 1.65 * d * 4 / 6, places=3)
        self.assertTrue(p["alerta"])  # sin saldo ni pedidos
        OrdenCompra.objects.create(codigo="OC-T-9", insumo=self.ins["CEM"], proveedor=Proveedor.objects.first(),
                                   cantidad=Decimal("30000"))
        self.assertFalse(inv.politica_insumo(self.ins["CEM"])["alerta"])  # posición = 30.000 > ROP

    def test_06_plazo_real_reemplaza_tres_puntos(self):
        """CP-HU30-06 | Precisión del algoritmo | Integración
        Con N órdenes recibidas el plazo real reemplaza a la estimación
        Entrada: N = 3 (parámetro); 2 y luego 3 órdenes de acero recibidas en 2 días hábiles
        Esperado: con 2 sigue «tres puntos (gerencia)»; con 3, «3 órdenes registradas», L = 2 y σL = 0"""
        Parametro.objects.filter(clave="ordenes-minimas-plazo").update(valor=3)
        prov = Proveedor.objects.first()
        lunes = self.hoy - timedelta(days=self.hoy.weekday() + 14)
        for k in range(3):
            OrdenCompra.objects.create(codigo=f"OC-R-{k}", insumo=self.ins["ACE"], proveedor=prov, cantidad=1000,
                                       fecha_pedido=lunes + timedelta(days=k), fecha_recepcion=lunes + timedelta(days=k + 2),
                                       estado=OrdenCompra.RECIBIDA)
            L, sL, origen = inv.plazo_tres_puntos(self.ins["ACE"])
            if k < 2:
                self.assertEqual(origen, "tres puntos (gerencia)")
        self.assertEqual((L, sL, origen), (2, 0.0, "3 órdenes registradas"))

    def test_07_almacen(self):
        """CP-HU30-07 | Precisión del algoritmo | Unitaria
        El lote respeta el espacio del almacén
        Entrada: cemento sin lote fijado (EOQ 43.734) con almacén de 40.000 kg; luego lote fijado de 43.734
        Esperado: sin fijar, lote = 40.000 − SS ≈ 30.270; fijado, se avisa que SS + lote supera el almacén"""
        m = calc.modelo_clase_a(2768535, 313, 1.93, 1, 1, 5, capacidad_almacen=40000)
        self.assertAlmostEqual(m["lote"], 30270, delta=1)
        self.assertEqual((m["origen_lote"], m["excede_almacen"]), ("limitado por el almacén", False))
        m = calc.modelo_clase_a(2768535, 313, 1.93, 1, 1, 5, capacidad_almacen=40000, lote_fijado=43734)
        self.assertTrue(m["excede_almacen"])

    def test_08_clases_b_y_c(self):
        """CP-HU30-08 | Precisión del algoritmo | Integración
        Política de las clases B y C (Cuadro 5.2)
        Entrada: arena (B) con 59 m³ y grava (C) con 61 m³; umbrales de 60 m³
        Esperado: arena con revisión continua y alerta; grava con revisión semanal y sin alerta"""
        inv.clasificar_abc(guardar=True)
        inv.registrar_ingreso(self.ins["ARE"], 59)
        inv.registrar_ingreso(self.ins["GRA"], 61)
        are, gra = inv.politica_insumo(self.ins["ARE"]), inv.politica_insumo(self.ins["GRA"])
        self.assertEqual((are["clase"], are["alerta"]), ("B", True))
        self.assertIn("Continua", are["revision"])
        self.assertEqual((gra["clase"], gra["revision"], gra["alerta"]), ("C", "Semanal", False))

    def test_09_formulario_plazo(self):
        """CP-HU30-09 | Validación de entrada | Caja negra
        La gerencia edita los tres puntos y el lote
        Entrada: mínimo 3 > más probable 1; lote negativo; luego 1; 2; 5 y lote 25.000
        Esperado: los dos primeros se rechazan; el último se guarda y el ROP pasa a 30.368"""
        self.entrar("gerencia")
        url = reverse("inventario:insumo", args=[self.ins["CEM"].pk])
        base = {"plazo_min_d": "1", "plazo_probable_d": "1", "plazo_max_d": "5", "lote_adoptado": "27660",
                "capacidad_almacen": "40000", "umbral_gerencia": "10000"}
        r = self.sin_error_servidor(self.client.post(url, {**base, "plazo_min_d": "3"}))
        self.assertContains(r, "mínimo ≤ más probable ≤ máximo")
        r = self.sin_error_servidor(self.client.post(url, {**base, "lote_adoptado": "-5"}))
        self.assertContains(r, "negativo")
        self.client.post(url, {**base, "plazo_probable_d": "2", "lote_adoptado": "25000"})
        inv.clasificar_abc(guardar=True)
        self.ins["CEM"].refresh_from_db()
        p = inv.politica_insumo(self.ins["CEM"])
        self.assertAlmostEqual(p["ROP"], 30368, delta=1)
        self.assertEqual(round(p["lote"]), 25000)
        self.entrar("almacen")
        self.client.post(url, {**base, "lote_adoptado": "1"})
        self.ins["CEM"].refresh_from_db()
        self.assertEqual(self.ins["CEM"].lote_adoptado, Decimal("25000"))  # el almacén no cambia la política
