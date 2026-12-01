"""Prueba 3: inventario — consumo automático por dosificación, despacho y saldos nunca negativos."""
from decimal import Decimal

from apps.inventario import servicios as inv
from apps.inventario.models import MovimientoInventario, saldo_insumo
from apps.pedidos import servicios as ped
from apps.pedidos.models import Cliente, LineaPedido, Pedido
from apps.produccion import servicios as prod
from apps.produccion.models import Corrida

from .base import BaseTest


class InventarioTest(BaseTest):
    def test_cerrar_corrida_descuenta_segun_dosificacion(self):
        self.stock_mp()
        c = self.corrida("VP2", 4, piezas=((4.50, 12), (4.30, 12)))
        antes = {k: saldo_insumo(v) for k, v in self.ins.items()}
        # 12 × 4,50 + 12 × 4,30 = 105,6 m por hilera → remanente 165 − 105,6 = 59,4 m
        prod.cerrar_corrida(c, {}, Decimal("59.4"))
        # ml vaciados = 14 × 165 = 2.310 → hormigón = 2.310 × 0,007 = 16,17 m³
        esperado = {"CEM": Decimal("16.17") * 357, "ARE": Decimal("16.17") * Decimal("0.87"),
                    "GRA": Decimal("16.17") * Decimal("0.55"), "ACE": Decimal("2310") * Decimal("0.578")}
        for cod, cant in esperado.items():
            self.assertAlmostEqual(float(antes[cod] - saldo_insumo(self.ins[cod])), float(cant), places=2, msg=cod)
        self.assertEqual(saldo_insumo(self.ins["ADI"]), antes["ADI"])  # la vigueta no usa aditivo
        # Trazabilidad corrida → lote
        self.assertTrue(MovimientoInventario.objects.filter(corrida=c, lote__isnull=False).exists())
        # Producto terminado: 168 piezas de 4,50 y 168 de 4,30
        self.assertEqual(inv.saldo_pt(self.prod["VP2"], "4.50"), 168)
        self.assertEqual(inv.saldo_pt(self.prod["VP2"], "4.30"), 168)
        c.refresh_from_db()
        self.assertEqual(c.estado, Corrida.CERRADA)
        self.assertAlmostEqual(float(c.ml_efectivos), 1478.4, places=2)

    def test_sin_saldo_no_se_cierra_ni_queda_negativo(self):
        self.stock_mp({"CEM": 1000, "ACE": 10000, "ARE": 100, "GRA": 100})  # cemento insuficiente
        c = self.corrida("VP2", 4)
        with self.assertRaises(inv.SaldoInsuficiente):
            prod.cerrar_corrida(c, {}, Decimal("59.4"))
        c.refresh_from_db()
        self.assertEqual(c.estado, Corrida.PROGRAMADA)  # la transacción se revirtió completa
        self.assertEqual(saldo_insumo(self.ins["CEM"]), Decimal("1000"))
        self.assertEqual(saldo_insumo(self.ins["ACE"]), Decimal("10000"))
        self.assertEqual(inv.saldo_pt(self.prod["VP2"], "4.50"), 0)

    def test_ajuste_por_conteo_es_la_unica_correccion(self):
        self.stock_mp({"CEM": 1000})
        inv.ajustar_por_conteo(self.ins["CEM"], 800)
        self.assertEqual(saldo_insumo(self.ins["CEM"]), Decimal("800"))
        inv.ajustar_por_conteo(self.ins["CEM"], 1200)
        self.assertEqual(saldo_insumo(self.ins["CEM"]), Decimal("1200"))
        with self.assertRaises(ValueError):
            inv.ajustar_por_conteo(self.ins["CEM"], -5)

    def test_consumo_fifo_por_lote(self):
        l1 = inv.registrar_ingreso(self.ins["CEM"], 1000, fecha=self.dias(-3))
        l2 = inv.registrar_ingreso(self.ins["CEM"], 1000, fecha=self.dias(-1))
        inv.consumir(self.ins["CEM"], 1500)
        l1.refresh_from_db(), l2.refresh_from_db()
        self.assertEqual(l1.saldo, 0)
        self.assertEqual(l2.saldo, 500)

    def test_despacho_descuenta_producto_terminado(self):
        inv.entrada_pt(self.prod["VP1"], "3.50", 140, "F1")
        inv.entrada_pt(self.prod["VP1"], "3.50", 60, "F2")
        pedido = Pedido.objects.create(codigo="SO900100", cliente=Cliente.objects.create(codigo="CLI-9"),
                                       fecha_solicitada=self.dias(1), fecha_comprometida=self.dias(1))
        linea = LineaPedido.objects.create(pedido=pedido, producto=self.prod["VP1"], longitud_m=Decimal("3.50"),
                                           cantidad=150, atender_de_stock=True)
        self.reservado(pedido)
        ped.registrar_despacho(pedido, {linea.pk: 150})
        self.assertEqual(inv.saldo_pt(self.prod["VP1"], "3.50"), 50)
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.DESPACHADO)
        # No se puede despachar lo que no hay en el patio
        p2 = Pedido.objects.create(codigo="SO900101", cliente=pedido.cliente, fecha_solicitada=self.dias(1))
        l2 = LineaPedido.objects.create(pedido=p2, producto=self.prod["VP1"], longitud_m=Decimal("3.50"), cantidad=80)
        self.reservado(p2)
        with self.assertRaises(inv.SaldoInsuficiente):
            ped.registrar_despacho(p2, {l2.pk: 80})
        self.assertEqual(inv.saldo_pt(self.prod["VP1"], "3.50"), 50)

    def test_stock_de_emergencia_y_punto_de_reorden(self):
        # El stock de emergencia queda como referencia
        self.assertEqual(inv.stock_emergencia_de(4.0), 140)   # 10 camadas × 14
        self.assertEqual(inv.stock_emergencia_de(6.0), 70)    # 5 camadas × 14
        self.assertEqual(inv.stock_emergencia_de(3.0), 0)
        # La alerta usa el punto de reorden por longitud: única longitud vendida → todo el SS de 20.100 ml
        inv.entrada_pt(self.prod["VP2"], "4.30", 300, "F3")
        inv.salida_pt(self.prod["VP2"], "4.30", 174)            # quedan 126 piezas
        fila = [f for f in inv.resumen_pt() if f["longitud"] == Decimal("4.30")][0]
        self.assertGreaterEqual(fila["rop"], 20100 / 4.30)
        self.assertTrue(fila["alerta"])

    def test_abc_reproduce_tabla_4_5(self):
        clases = {f["clave"]: f["clase"] for f in inv.clasificar_abc()}
        self.assertEqual(clases, {"CEM": "A", "ACE": "A", "ARE": "B", "GRA": "C", "ADI": "C"})
        filas = {f["clave"]: f for f in inv.clasificar_abc()}
        self.assertAlmostEqual(filas["ACE"]["acumulado"], 84.5, places=1)
