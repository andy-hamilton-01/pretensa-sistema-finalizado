"""Utilidades comunes de la matriz de pruebas por historia de usuario.

Cada caso de prueba lleva en su docstring la ficha que se publica en el informe:

    CP-HUxx-nn | Categoría | Tipo
    Título del caso
    Entrada: datos de entrada
    Esperado: resultado esperado

Categorías: Validación de entrada · Precisión del algoritmo · Comportamiento de la interfaz · Integridad de datos
Tipos: Unitaria · Integración · Caja negra
"""
from django.urls import reverse

from .base import BaseTest


class MatrizTest(BaseTest):
    """Base con ayudas para enviar formularios como lo haría el usuario (caja negra)."""

    def datos_pedido(self, codigo="SO900500", lineas=(("LH 16/60", "4.33", "20"),), confirmacion=None,
                     solicitada=None, guardar=True, cliente="CLI-0100"):
        datos = {
            "codigo": codigo, "cliente_codigo": cliente,
            "fecha_confirmacion": (confirmacion or self.hoy).isoformat(),
            "fecha_solicitada": (solicitada or self.dias(15)).isoformat(), "observacion": "",
            "lineas-TOTAL_FORMS": str(max(1, len(lineas))), "lineas-INITIAL_FORMS": "0",
            "lineas-MIN_NUM_FORMS": "1", "lineas-MAX_NUM_FORMS": "1000",
        }
        for i, (prod, lon, cant) in enumerate(lineas):
            pk = self.prod[prod].pk if prod in self.prod else prod
            datos.update({f"lineas-{i}-producto": pk, f"lineas-{i}-longitud_m": lon, f"lineas-{i}-cantidad": cant})
        if guardar:
            datos["guardar"] = "1"
        return datos

    def enviar_pedido(self, **kw):
        return self.client.post(reverse("pedidos:crear"), self.datos_pedido(**kw))

    def sin_error_servidor(self, respuesta):
        self.assertLess(respuesta.status_code, 500, "La página respondió con un error del servidor")
        return respuesta
