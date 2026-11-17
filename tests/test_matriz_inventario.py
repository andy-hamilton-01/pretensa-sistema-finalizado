"""Matriz de pruebas — Inventario (HU-08, HU-13, HU-14 y HU-15)."""
from datetime import timedelta
from decimal import Decimal, ROUND_DOWN

from django.urls import reverse

from apps.catalogo.models import Parametro, Proveedor
from apps.inventario import servicios as inv
from apps.inventario.models import LoteMateriaPrima, MovimientoInventario, OrdenCompra, saldo_insumo

from .matriz import MatrizTest


class HU08OrdenesCompraTest(MatrizTest):
    def setUp(self):
        self.entrar("gerencia")
        self.prov = Proveedor.objects.get(codigo="CEM-01")

    def orden(self, codigo="OC-T-001", cantidad="27500", fecha=None, insumo="CEM"):
        return self.sin_error_servidor(self.client.post(reverse("inventario:ordenes"), {
            "codigo": codigo, "insumo": self.ins[insumo].pk, "proveedor": self.prov.pk, "cantidad": cantidad,
            "fecha_pedido": (fecha or self.hoy).isoformat()}))

    def test_01_orden_valida(self):
        """CP-HU08-01 | Integridad de datos | Caja negra
        Registro de una orden de compra
        Entrada: OC-T-001, cemento, SOBOCE, 27.500 kg, fecha de pedido hoy
        Esperado: queda pendiente con su fecha de pedido"""
        self.assertEqual(self.orden().status_code, 302)
        self.assertEqual(OrdenCompra.objects.get().estado, OrdenCompra.PENDIENTE)

    def test_02_cantidad_no_positiva(self):
        """CP-HU08-02 | Validación de entrada | Caja negra
        Cantidad cero o negativa
        Entrada: cantidad 0 y −100
        Esperado: se rechazan"""
        for cant in ("0", "-100"):
            with self.subTest(cantidad=cant):
                self.orden(cantidad=cant)
                self.assertFalse(OrdenCompra.objects.exists())

    def test_03_codigo_duplicado(self):
        """CP-HU08-03 | Integridad de datos | Caja negra
        Código de orden repetido
        Entrada: OC-T-001 dos veces
        Esperado: el segundo se rechaza"""
        self.orden()
        self.assertEqual(self.orden().status_code, 200)
        self.assertEqual(OrdenCompra.objects.count(), 1)

    def test_04_fecha_futura(self):
        """CP-HU08-04 | Validación de entrada | Caja negra
        Fecha de pedido futura
        Entrada: fecha de pedido dentro de 5 días
        Esperado: se rechaza; el plazo de reposición se mide desde un pedido real"""
        self.orden(fecha=self.dias(5))
        self.assertFalse(OrdenCompra.objects.exists())

    def test_05_plazo_real(self):
        """CP-HU08-05 | Precisión del algoritmo | Integración
        Plazo de reposición medido
        Entrada: pedido hace 6 días; recepción hace 2 días
        Esperado: plazo = 4 días y la orden pasa a Recibida"""
        oc = OrdenCompra.objects.create(codigo="OC-T-9", insumo=self.ins["CEM"], proveedor=self.prov, cantidad=27500,
                                        fecha_pedido=self.dias(-6))
        inv.registrar_ingreso(self.ins["CEM"], 27500, proveedor=self.prov, fecha=self.dias(-2), orden_compra=oc)
        oc.refresh_from_db()
        self.assertEqual((oc.estado, oc.plazo_dias), (OrdenCompra.RECIBIDA, 4))

    def test_06_almacen_no_crea(self):
        """CP-HU08-06 | Validación de entrada | Caja negra
        Almacén intenta crear una orden (solo puede recibirla)
        Entrada: usuario almacen envía el formulario
        Esperado: no se crea la orden"""
        self.client.logout()
        self.entrar("almacen")
        self.orden()
        self.assertFalse(OrdenCompra.objects.exists())


class HU13IngresoTest(MatrizTest):
    def setUp(self):
        self.entrar("almacen")

    def ingreso(self, cantidad="1000", fecha=None, insumo="CEM", oc=None, proveedor=None):
        return self.sin_error_servidor(self.client.post(reverse("inventario:ingreso"), {
            "insumo": self.ins[insumo].pk, "proveedor": proveedor or "", "orden_compra": oc.pk if oc else "",
            "cantidad": cantidad, "guia": "G-123", "fecha": fecha.isoformat() if hasattr(fecha, "isoformat") else (fecha or self.hoy.isoformat())}))

    def test_01_ingreso_valido(self):
        """CP-HU13-01 | Integridad de datos | Caja negra
        Ingreso de cemento
        Entrada: 1.000 kg, guía G-123, fecha hoy
        Esperado: se crea un lote con saldo 1.000 kg y un movimiento de ingreso"""
        self.assertEqual(self.ingreso().status_code, 302)
        lote = LoteMateriaPrima.objects.get()
        self.assertEqual((lote.cantidad, lote.saldo, lote.guia), (Decimal("1000"), Decimal("1000"), "G-123"))

    def test_02_cantidad_invalida(self):
        """CP-HU13-02 | Validación de entrada | Caja negra
        Cantidad cero, negativa o texto
        Entrada: 0; −50; 'mil'
        Esperado: se rechazan y no se crea ningún lote"""
        for cant in ("0", "-50", "mil"):
            with self.subTest(cantidad=cant):
                self.assertEqual(self.ingreso(cantidad=cant).status_code, 200)
                self.assertFalse(LoteMateriaPrima.objects.exists())

    def test_03_orden_de_otro_insumo(self):
        """CP-HU13-03 | Validación de entrada | Caja negra
        Ingreso de arena contra una orden de cemento
        Entrada: insumo arena, orden de compra de cemento
        Esperado: error «La orden de compra es de otro insumo»"""
        oc = OrdenCompra.objects.create(codigo="OC-1", insumo=self.ins["CEM"], proveedor=Proveedor.objects.get(codigo="CEM-01"),
                                        cantidad=27500, fecha_pedido=self.dias(-2))
        r = self.ingreso(insumo="ARE", oc=oc)
        self.assertContains(r, "otro insumo")

    def test_04_recepcion_antes_del_pedido(self):
        """CP-HU13-04 | Validación de entrada | Caja negra
        Recepción anterior a la fecha de pedido
        Entrada: orden pedida hace 2 días; recepción con fecha de hace 5 días
        Esperado: error «La recepción no puede ser anterior al pedido»"""
        oc = OrdenCompra.objects.create(codigo="OC-2", insumo=self.ins["CEM"], proveedor=Proveedor.objects.get(codigo="CEM-01"),
                                        cantidad=27500, fecha_pedido=self.dias(-2))
        r = self.ingreso(fecha=self.dias(-5), oc=oc)
        self.assertContains(r, "anterior al pedido")

    def test_05_fecha_futura(self):
        """CP-HU13-05 | Validación de entrada | Caja negra
        Ingreso con fecha futura
        Entrada: fecha = dentro de 3 días
        Esperado: se rechaza; no se puede recibir material que aún no llegó"""
        self.ingreso(fecha=self.dias(3))
        self.assertFalse(LoteMateriaPrima.objects.exists())

    def test_06_precision_decimal(self):
        """CP-HU13-06 | Precisión del algoritmo | Unitaria
        Sin errores de redondeo en los saldos
        Entrada: ingreso de 1,00 m³ de arena y diez consumos de 0,10 m³
        Esperado: saldo exactamente 0,000 (aritmética decimal, no de coma flotante)"""
        inv.registrar_ingreso(self.ins["ARE"], "1.00")
        for _ in range(10):
            inv.consumir(self.ins["ARE"], "0.1")
        self.assertEqual(saldo_insumo(self.ins["ARE"]), Decimal("0"))

    def test_07_fifo_tres_lotes(self):
        """CP-HU13-07 | Precisión del algoritmo | Unitaria
        Consumo FIFO a través de tres lotes
        Entrada: lotes de 100, 200 y 300 kg (en ese orden); consumo de 350 kg
        Esperado: saldos 0, 0 y 250 kg; tres movimientos ligados a sus lotes"""
        l1 = inv.registrar_ingreso(self.ins["CEM"], 100, fecha=self.dias(-3))
        l2 = inv.registrar_ingreso(self.ins["CEM"], 200, fecha=self.dias(-2))
        l3 = inv.registrar_ingreso(self.ins["CEM"], 300, fecha=self.dias(-1))
        movs = inv.consumir(self.ins["CEM"], 350)
        for l in (l1, l2, l3):
            l.refresh_from_db()
        self.assertEqual([l1.saldo, l2.saldo, l3.saldo], [0, 0, 250])
        self.assertEqual([m.lote_id for m in movs], [l1.pk, l2.pk, l3.pk])


class HU14AjusteTest(MatrizTest):
    def setUp(self):
        inv.registrar_ingreso(self.ins["CEM"], 1000)
        self.entrar("almacen")

    def test_01_ajustes(self):
        """CP-HU14-01 | Precisión del algoritmo | Caja negra
        Ajuste por conteo hacia abajo y hacia arriba
        Entrada: saldo 1.000; conteos 800 y luego 1.250,50
        Esperado: el saldo queda exactamente en 800 y luego en 1.250,50, con movimientos de ajuste y usuario"""
        for conteo in ("800", "1250.50"):
            self.client.post(reverse("inventario:ajuste"), {"mp": "1", "insumo": self.ins["CEM"].pk, "saldo_fisico": conteo})
            self.assertEqual(saldo_insumo(self.ins["CEM"]), Decimal(conteo))
        self.assertTrue(MovimientoInventario.objects.filter(tipo="ajuste", usuario__username="almacen").exists())

    def test_02_conteo_negativo(self):
        """CP-HU14-02 | Validación de entrada | Caja negra
        Conteo físico negativo
        Entrada: saldo contado −10
        Esperado: se rechaza; el saldo sigue en 1.000"""
        self.client.post(reverse("inventario:ajuste"), {"mp": "1", "insumo": self.ins["CEM"].pk, "saldo_fisico": "-10"})
        self.assertEqual(saldo_insumo(self.ins["CEM"]), Decimal("1000"))

    def test_03_pt_longitud_invalida(self):
        """CP-HU14-03 | Validación de entrada | Caja negra
        Conteo de producto terminado con longitud inválida
        Entrada: VP1 con longitud −3,00 m y con 9,00 m (fuera del rango 1,00–4,00)
        Esperado: se rechazan; no se crea existencia"""
        for lon in ("-3.00", "9.00"):
            with self.subTest(longitud=lon):
                self.client.post(reverse("inventario:ajuste"), {"pt": "1", "producto": self.prod["VP1"].pk, "longitud": lon,
                                                               "ubicacion": "F1", "conteo": "14"})
                self.assertEqual(inv.saldo_pt(self.prod["VP1"], lon), 0)

    def test_04_pt_valido(self):
        """CP-HU14-04 | Integridad de datos | Caja negra
        Conteo de producto terminado
        Entrada: VP1 3,00 m en F3, conteo 42
        Esperado: existencia 42 en F3"""
        self.client.post(reverse("inventario:ajuste"), {"pt": "1", "producto": self.prod["VP1"].pk, "longitud": "3.00",
                                                       "ubicacion": "F3", "conteo": "42"})
        self.assertEqual(inv.saldo_pt(self.prod["VP1"], "3.00"), 42)


class HU15ReordenTest(MatrizTest):
    def preparar_consumo(self):
        inv.registrar_ingreso(self.ins["CEM"], 100000, fecha=self.dias(-10))
        for d, cant in ((-4, 9000), (-3, 13000), (-2, 9000), (-1, 13000)):
            inv.consumir(self.ins["CEM"], cant, fecha=inv.momento(self.dias(d), 10))

    def test_01_limite_de_la_alerta(self):
        """CP-HU15-01 | Precisión del algoritmo | Integración
        Límite exacto de la alerta de reorden
        Entrada: consumo diario 9.000 / 13.000 kg; saldo = ROP y saldo = ROP + 1 kg
        Esperado: con saldo = ROP hay alerta; con ROP + 1 no"""
        self.preparar_consumo()
        rop = Decimal(str(inv.punto_reorden_insumo(self.ins["CEM"])["ROP"])).quantize(Decimal("0.01"), ROUND_DOWN)
        inv.ajustar_por_conteo(self.ins["CEM"], rop)
        self.assertTrue(inv.punto_reorden_insumo(self.ins["CEM"])["alerta"])
        inv.ajustar_por_conteo(self.ins["CEM"], rop + 1)
        self.assertFalse(inv.punto_reorden_insumo(self.ins["CEM"])["alerta"])

    def test_02_valor_manual(self):
        """CP-HU15-02 | Precisión del algoritmo | Integración
        ROP del sistema frente al cálculo manual con movimientos reales
        Entrada: 4 días de consumo (d̄ = 11.000 kg, σd = 2.000 kg), L supuesto = 2 días, 95 %
        Esperado: SS = 1,644854 × 2.000 × √2 = 4.652,35 kg; ROP = 22.000 + 4.652,35 = 26.652,35 kg"""
        self.preparar_consumo()
        d = inv.punto_reorden_insumo(self.ins["CEM"])
        self.assertEqual((d["d_media"], d["sigma_d"], d["L"]), (11000, 2000, 2))
        self.assertAlmostEqual(d["SS"], 4652.35, places=2)
        self.assertAlmostEqual(d["ROP"], 26652.35, places=2)

    def test_03_sin_consumo(self):
        """CP-HU15-03 | Precisión del algoritmo | Unitaria
        Insumo sin consumos registrados
        Entrada: grava sin movimientos de consumo
        Esperado: ROP = 0, sin alerta y sin división por cero en la cobertura"""
        d = inv.punto_reorden_insumo(self.ins["GRA"])
        self.assertEqual((d["ROP"], d["alerta"], d["cobertura_dias"]), (0.0, False, None))

    def test_04_nivel_servicio_invalido(self):
        """CP-HU15-04 | Validación de entrada | Caja negra
        Parámetro de nivel de servicio fuera de rango
        Entrada: el administrador escribe nivel de servicio = 1,5
        Esperado: se rechaza con un mensaje; las pantallas de inventario siguen funcionando"""
        self.entrar("admin")
        p = Parametro.objects.get(clave="nivel-servicio")
        self.client.post(reverse("catalogo:parametros"), {f"p_{p.pk}": "1.5"})
        p.refresh_from_db()
        self.assertEqual(p.valor, Decimal("0.95"))
        self.sin_error_servidor(self.client.get(reverse("inventario:insumos")))

    def test_05_pantalla_alerta(self):
        """CP-HU15-05 | Comportamiento de la interfaz | Caja negra
        Alerta visible en la pantalla de materia prima
        Entrada: cemento con saldo bajo el ROP
        Esperado: la fila aparece resaltada con la etiqueta «Reponer»"""
        self.preparar_consumo()
        inv.ajustar_por_conteo(self.ins["CEM"], 5000)
        self.entrar("almacen")
        r = self.client.get(reverse("inventario:insumos"))
        self.assertContains(r, "Reponer")
