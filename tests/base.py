"""Datos comunes para las pruebas: catálogo real, roles y usuarios de prueba."""
from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.catalogo.models import Insumo, Pista, Producto
from apps.inventario import servicios as inv
from apps.produccion.models import Corrida, PiezaCorrida

CLAVE = "pretensa2026"


class BaseTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("sembrar", stdout=StringIO())
        cls.hoy = timezone.localdate()
        cls.ins = {i.codigo: i for i in Insumo.objects.all()}
        cls.prod = {p.codigo: p for p in Producto.objects.select_related("familia__maquina", "molde")}
        cls.pistas = {p.numero: p for p in Pista.objects.all()}

    def entrar(self, usuario):
        self.assertTrue(self.client.login(username=usuario, password=CLAVE))

    def stock_mp(self, cantidades=None):
        for cod, cant in (cantidades or {"CEM": 50000, "ACE": 10000, "ARE": 100, "GRA": 100, "ADI": 100}).items():
            inv.registrar_ingreso(self.ins[cod], cant)

    def corrida(self, producto="VP2", pista=4, fecha=None, piezas=((4.50, 12), (4.30, 12)), estado=Corrida.PROGRAMADA):
        p = self.prod[producto]
        pista = self.pistas[pista]
        c = Corrida.objects.create(
            codigo=f"T{pista.numero}-{Corrida.objects.count() + 1}", fecha=fecha or self.hoy, pista=pista, producto=p,
            maquina=p.familia.maquina, molde=p.molde, hileras=p.hileras, longitud_pista_m=pista.longitud_m, estado=estado,
        )
        for longitud, por_hilera in piezas:
            PiezaCorrida.objects.create(corrida=c, longitud_m=Decimal(str(longitud)), piezas_por_hilera=por_hilera,
                                        cantidad_plan=por_hilera * p.hileras)
        return c

    def dias(self, n):
        return self.hoy + timedelta(days=n)
