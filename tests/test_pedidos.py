"""Prueba 5: la fecha comprometida sigue la regla del Capítulo V (5.2.1.5), respeta la capacidad
y el atraso se marca solo."""
from datetime import timedelta
from decimal import Decimal

from apps.inventario import servicios as inv
from apps.pedidos import servicios as ped
from apps.pedidos.models import Cliente, LineaPedido, Pedido
from apps.produccion.models import Corrida

from .base import BaseTest


class PedidosTest(BaseTest):
    def lineas(self, producto, longitud, cantidad):
        return [{"producto": self.prod[producto], "longitud": Decimal(str(longitud)), "cantidad": cantidad}]

    def test_promesa_respeta_capacidad_de_pistas(self):
        self.stock_mp({"CEM": 200000, "ACE": 50000, "ARE": 500, "GRA": 500, "ADI": 500})
        manana = self.manana_habil()
        libre = ped.promesa_entrega(self.lineas("LH 16/60", 4.33, 40), self.hoy)
        self.assertEqual(libre["fecha"], self.habiles(3, manana))  # vaciado + 1 curado/corte + 2 de margen
        # Se ocupan las pistas 1, 2 y 3 (las únicas de losa) los 3 días hábiles siguientes
        dias = [manana, self.habiles(1, manana), self.habiles(2, manana)]
        for d in dias:
            for pista in (1, 2, 3):
                self.corrida("VP1", pista, fecha=d, piezas=((3.0, 50),))
        ocupada = ped.promesa_entrega(self.lineas("LH 16/60", 4.33, 40), self.hoy)
        self.assertEqual(ocupada["fecha"], self.habiles(3, self.habiles(3, manana)))

    def test_promesa_respeta_capacidad_de_la_maquina(self):
        # Con la extrusora limitada a 2 corridas por día (parámetro CapacidadPlanta), la 3.ª pasa al día hábil siguiente
        from apps.catalogo.models import CapacidadPlanta

        CapacidadPlanta.objects.update(corridas_dia_extrusora=2)
        self.stock_mp({"CEM": 200000, "ACE": 10000, "ARE": 500, "GRA": 500, "ADI": 500})
        lineas = self.lineas("LH 16/60", 4.33, 2 * 3 * 37)  # 111 posiciones por hilera ≈ 3 corridas
        r = ped.promesa_entrega(lineas, self.hoy)
        self.assertEqual(r["fecha"], self.habiles(4, self.manana_habil()))

    def test_vigueta_con_stock_se_promete_en_24_h(self):
        inv.entrada_pt(self.prod["VP2"], "4.30", 140, "F1")
        r = ped.promesa_entrega(self.lineas("VP2", 4.30, 100), self.hoy)
        self.assertEqual(r["fecha"], self.habiles(1))
        self.assertTrue(r["stock"][0])
        # Sin saldo suficiente debe ir a producción (no se promete 24 h)
        r2 = ped.promesa_entrega(self.lineas("VP2", 4.30, 200), self.hoy)
        self.assertFalse(r2["stock"][0])
        self.assertGreater(r2["fecha"], self.dias(1))

    def test_pedidos_comprometidos_reservan_capacidad(self):
        from apps.catalogo.models import CapacidadPlanta

        CapacidadPlanta.objects.update(corridas_dia_extrusora=2)
        self.stock_mp({"CEM": 200000, "ACE": 10000, "ARE": 500, "GRA": 500, "ADI": 500})
        cliente = Cliente.objects.create(codigo="CLI-1")
        for k in range(3):  # 3 pedidos de losa de 1 corrida cada uno, aún sin programar
            p = Pedido.objects.create(codigo=f"SO90020{k}", cliente=cliente, fecha_solicitada=self.dias(15))
            LineaPedido.objects.create(pedido=p, producto=self.prod["LH 16/60"], longitud_m=Decimal("4.33"), cantidad=40)
            ped.comprometer(p)
        fechas = sorted(Pedido.objects.values_list("fecha_comprometida", flat=True))
        m = self.manana_habil()
        self.assertEqual(fechas, [self.habiles(3, m), self.habiles(3, m), self.habiles(4, m)])  # 2 por día (extrusora)

    def test_atrasado_si_se_despacha_despues_de_lo_comprometido(self):
        cliente = Cliente.objects.create(codigo="CLI-2")
        p = Pedido.objects.create(codigo="SO900300", cliente=cliente, fecha_confirmacion=self.dias(-5),
                                  fecha_solicitada=self.dias(-3), fecha_comprometida=self.dias(-3))
        l = LineaPedido.objects.create(pedido=p, producto=self.prod["VP1"], longitud_m=Decimal("3.00"), cantidad=14,
                                       atender_de_stock=True)
        self.assertTrue(p.atrasado)  # vencido sin despachar
        self.reservado(p)
        inv.entrada_pt(self.prod["VP1"], "3.00", 14, "F1")
        ped.registrar_despacho(p, {l.pk: 14}, fecha=self.dias(-1))
        p.refresh_from_db()
        self.assertEqual(p.estado, Pedido.DESPACHADO)
        self.assertTrue(p.atrasado)
        self.assertEqual(p.dias_atraso(), 2)
        self.assertFalse(p.cumplio_comprometida)

    def test_a_tiempo(self):
        cliente = Cliente.objects.create(codigo="CLI-3")
        p = Pedido.objects.create(codigo="SO900301", cliente=cliente, fecha_confirmacion=self.dias(-3),
                                  fecha_solicitada=self.dias(-1), fecha_comprometida=self.dias(-1))
        l = LineaPedido.objects.create(pedido=p, producto=self.prod["VP1"], longitud_m=Decimal("3.00"), cantidad=14)
        inv.entrada_pt(self.prod["VP1"], "3.00", 14, "F1")
        self.reservado(p)
        ped.registrar_despacho(p, {l.pk: 14}, fecha=self.dias(-2))  # no se admiten despachos con fecha futura
        p.refresh_from_db()
        self.assertFalse(p.atrasado)
        self.assertTrue(p.cumplio_comprometida)

    def test_estados_del_pedido(self):
        from apps.produccion import servicios as prod
        from apps.produccion.models import PiezaCorrida

        self.stock_mp()
        cliente = Cliente.objects.create(codigo="CLI-4")
        p = Pedido.objects.create(codigo="SO900400", cliente=cliente, fecha_solicitada=self.dias(10), fecha_comprometida=self.dias(5))
        l = LineaPedido.objects.create(pedido=p, producto=self.prod["LH 16/60"], longitud_m=Decimal("4.33"), cantidad=20)
        self.assertEqual(p.actualizar_estado(), Pedido.CONFIRMADO)
        c = self.corrida("LH 16/60", 1, piezas=())
        PiezaCorrida.objects.create(corrida=c, longitud_m=Decimal("4.33"), piezas_por_hilera=10, cantidad_plan=20, linea_pedido=l)
        self.assertEqual(p.actualizar_estado(), Pedido.PROGRAMADO)
        prod.iniciar_corrida(c)
        p.refresh_from_db()
        self.assertEqual(p.estado, Pedido.EN_PRODUCCION)
        prod.cerrar_corrida(c, {}, Decimal("121.7"), resistencia_transferencia="25")
        p.refresh_from_db()
        self.assertEqual(p.estado, Pedido.EN_PATIO)
        ped.reservar(p)
        p.refresh_from_db()
        self.assertEqual(p.estado, Pedido.RESERVADO)
        ped.registrar_despacho(p, {l.pk: 20})
        p.refresh_from_db()
        self.assertEqual(p.estado, Pedido.DESPACHADO)
        self.assertEqual(list(p.historial.values_list("estado", flat=True)),
                         [Pedido.PROGRAMADO, Pedido.EN_PRODUCCION, Pedido.EN_PATIO, Pedido.RESERVADO, Pedido.DESPACHADO])
