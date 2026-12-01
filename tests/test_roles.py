"""Prueba 1: autenticación por roles. Cada rol ve solo sus menús y una URL prohibida devuelve 403."""
from django.urls import reverse

from apps.cuentas.models import Auditoria
from apps.pedidos.models import Pedido

from .base import BaseTest

# (usuario, URL que SÍ puede abrir, URL prohibida)
CASOS = [
    ("gerencia", "produccion:programas", "inventario:ingreso"),
    ("comercial", "pedidos:crear", "inventario:insumos"),
    ("laboratorio", "produccion:corridas", "pedidos:crear"),
    ("almacen", "inventario:ingreso", "pedidos:lista"),
    ("pista", "produccion:programa_dia", "reportes:linea_base"),
    ("despacho", "pedidos:despachos", "produccion:programas"),
    ("consulta", "reportes:tablero", "produccion:corridas"),
]


class RolesTest(BaseTest):
    def test_anonimo_va_al_login(self):
        r = self.client.get(reverse("pedidos:lista"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("cuentas:login"), r["Location"])

    def test_permitido_y_prohibido_por_rol(self):
        for usuario, permitida, prohibida in CASOS:
            with self.subTest(usuario=usuario):
                self.entrar(usuario)
                self.assertEqual(self.client.get(reverse(permitida)).status_code, 200, permitida)
                self.assertEqual(self.client.get(reverse(prohibida)).status_code, 403, prohibida)
                self.client.logout()

    def test_menu_filtrado(self):
        self.entrar("almacen")
        html = self.client.get(reverse("inicio")).content.decode()
        self.assertIn("Ingreso de materia prima", html)
        self.assertNotIn("Nuevo pedido confirmado", html)
        self.assertIn("Tablero de indicadores", html)  # cada área ve sus indicadores
        self.assertNotIn("Línea base 2025", html)
        self.client.logout()
        self.entrar("comercial")
        html = self.client.get(reverse("inicio")).content.decode()
        self.assertIn("Nuevo pedido confirmado", html)
        self.assertNotIn("Ingreso de materia prima", html)

    def test_administrador_ve_todo(self):
        self.entrar("admin")
        for nombre in ("inventario:ingreso", "pedidos:crear", "reportes:tablero", "cuentas:auditoria"):
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 200, nombre)

    def test_auditoria_registra_usuario(self):
        self.entrar("comercial")
        datos = {
            "codigo": "SO900001", "cliente_codigo": "CLI-0001", "fecha_confirmacion": self.hoy.isoformat(),
            "fecha_solicitada": self.dias(20).isoformat(), "observacion": "",
            "lineas-TOTAL_FORMS": "1", "lineas-INITIAL_FORMS": "0", "lineas-MIN_NUM_FORMS": "1", "lineas-MAX_NUM_FORMS": "1000",
            "lineas-0-producto": self.prod["LH 16/60"].pk, "lineas-0-longitud_m": "4.33", "lineas-0-cantidad": "20",
            "guardar": "1",
        }
        r = self.client.post(reverse("pedidos:crear"), datos)
        self.assertEqual(r.status_code, 302)
        pedido = Pedido.objects.get(codigo="SO900001")
        self.assertIsNotNone(pedido.fecha_comprometida)
        self.assertTrue(Auditoria.objects.filter(usuario__username="comercial", modelo="pedido", objeto_id=str(pedido.pk)).exists())
