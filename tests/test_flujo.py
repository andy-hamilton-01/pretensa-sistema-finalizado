"""Flujo completo por la interfaz: pedido → programa → corrida → cierre → despacho."""
from decimal import Decimal

from django.urls import reverse

from apps.inventario import servicios as inv
from apps.pedidos.models import Pedido
from apps.produccion.models import Corrida, ProgramaProduccion

from .base import BaseTest


class FlujoCompletoTest(BaseTest):
    def test_de_la_confirmacion_al_despacho(self):
        self.stock_mp()
        # 1) Comercial registra el pedido confirmado en Odoo (P96) y el sistema compromete la fecha
        self.entrar("comercial")
        p96 = [(4.50, 2), (4.33, 26), (4.25, 12), (4.01, 13), (3.93, 7), (3.46, 2), (2.90, 1)]
        datos = {"codigo": "SO131841", "cliente_codigo": "CLI-0042", "fecha_confirmacion": self.hoy.isoformat(),
                 "fecha_solicitada": self.dias(15).isoformat(), "observacion": "", "guardar": "1",
                 "lineas-TOTAL_FORMS": str(len(p96)), "lineas-INITIAL_FORMS": "0", "lineas-MIN_NUM_FORMS": "1",
                 "lineas-MAX_NUM_FORMS": "1000"}
        for i, (l, n) in enumerate(p96):
            datos.update({f"lineas-{i}-producto": self.prod["LH 16/60"].pk, f"lineas-{i}-longitud_m": str(l), f"lineas-{i}-cantidad": str(n)})
        self.assertEqual(self.client.post(reverse("pedidos:crear"), datos).status_code, 302)
        pedido = Pedido.objects.get(codigo="SO131841")
        self.assertEqual(pedido.fecha_comprometida, self.habiles(3, self.manana_habil()))  # regla 3
        self.client.logout()

        # 2) Gerencia genera la propuesta, la guarda y la aprueba
        self.entrar("gerencia")
        r = self.client.post(reverse("produccion:programas"), {"desde": self.dias(1).isoformat(), "relleno": "on"})
        self.assertRedirects(r, reverse("produccion:propuesta"))
        self.assertContains(self.client.get(reverse("produccion:propuesta")), "SO131841")
        r = self.client.post(reverse("produccion:propuesta"), {"regla": "agrupado", "nombre": "Prueba"})
        programa = ProgramaProduccion.objects.get(nombre="Prueba")
        self.assertEqual(programa.corridas.count(), 1)
        self.client.post(reverse("produccion:programa", args=[programa.pk]), {"aprobar": "1"})
        programa.refresh_from_db()
        self.assertEqual(programa.estado, ProgramaProduccion.APROBADO)
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.PROGRAMADO)
        corrida = programa.corridas.get()
        self.assertEqual(corrida.fecha, self.dias(1))
        self.client.logout()

        # 3) Encargado de pista inicia el vaciado
        self.entrar("pista")
        self.client.post(reverse("produccion:corrida", args=[corrida.pk]), {"accion": "iniciar"})
        corrida.refresh_from_db()
        self.assertEqual(corrida.estado, Corrida.EN_PROCESO)
        self.client.logout()

        # 4) Laboratorio registra el corte y cierra la corrida
        self.entrar("laboratorio")
        datos = {"remanente_por_hilera": str(corrida.remanente_esperado_m), "ml_observados": "0", "ubicacion": "F4",
                 "resistencia_transferencia": "24.5"}
        datos.update({f"p_{p.pk}": p.cantidad_plan for p in corrida.piezas.all()})
        r = self.client.post(reverse("produccion:cerrar", args=[corrida.pk]), datos)
        self.assertEqual(r.status_code, 302)
        corrida.refresh_from_db()
        self.assertEqual(corrida.estado, Corrida.CERRADA)
        self.assertTrue(corrida.consumos.exists())
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.EN_PATIO)
        self.client.logout()

        # 4b) Comercial aparta las piezas en el patio (Reservado)
        self.entrar("comercial")
        self.client.post(reverse("pedidos:detalle", args=[pedido.pk]), {"reservar": "1", "ubicacion": "F4"})
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.RESERVADO)
        self.assertEqual(pedido.ubicacion_reserva, "F4")
        self.client.logout()

        # 5) Despacho entrega el pedido completo
        self.entrar("despacho")
        datos = {"fecha": self.hoy.isoformat(), "guia": "ABC-123"}
        datos.update({f"l_{l.pk}": l.cantidad for l in pedido.lineas.all()})
        self.assertEqual(self.client.post(reverse("pedidos:despachar", args=[pedido.pk]), datos).status_code, 302)
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.DESPACHADO)
        self.assertFalse(pedido.atrasado)
        self.assertEqual(inv.saldo_pt(self.prod["LH 16/60"], Decimal("4.33")), 0)
        self.assertEqual(inv.saldo_pt(self.prod["LH 16/60"], Decimal("4.01")), 1)  # la pieza de más quedó en stock
        self.client.logout()

        # 6) La trazabilidad llega del pedido a los lotes y al reporte PDF
        self.entrar("gerencia")
        r = self.client.get(reverse("reportes:trazabilidad"), {"q": "SO131841"})
        self.assertContains(r, corrida.codigo)
        self.assertContains(r, "CEM-")
        r = self.client.get(reverse("reportes:trazabilidad"), {"q": "SO131841", "formato": "pdf"})
        self.assertEqual(r["Content-Type"], "application/pdf")
