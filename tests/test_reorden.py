"""Prueba 4: punto de reorden y stock de seguridad contra el cálculo manual."""
import math
from datetime import timedelta
from statistics import NormalDist

from django.test import SimpleTestCase

from apps.inventario import servicios as inv
from apps.inventario.models import OrdenCompra
from apps.optimizacion.inventarios import punto_reorden

from .base import BaseTest


class ReordenFormulaTest(SimpleTestCase):
    def test_plazo_constante(self):
        # Consumo diario de cemento (kg): media 11.000, desviación poblacional 2.000; L = 4 días; 95 %
        consumos = [9000, 13000, 9000, 13000]
        r = punto_reorden(consumos, plazo_defecto=4, nivel_servicio=0.95)
        z = 1.6448536269514722
        self.assertAlmostEqual(r["d_media"], 11000)
        self.assertAlmostEqual(r["sigma_d"], 2000)
        self.assertAlmostEqual(r["z"], z, places=6)
        self.assertAlmostEqual(r["SS"], z * 2000 * math.sqrt(4), places=3)       # 6.579,41 kg
        self.assertAlmostEqual(r["ROP"], 11000 * 4 + z * 2000 * 2, places=3)     # 50.579,41 kg
        self.assertEqual(r["formula_ss"], "SS = z·σd·√L")

    def test_plazo_variable(self):
        consumos = [9000, 13000, 9000, 13000]
        plazos = [2, 4, 6]  # L = 4; σL = √(8/3)
        r = punto_reorden(consumos, plazos, nivel_servicio=0.90)
        z = NormalDist().inv_cdf(0.90)
        sL2 = 8 / 3
        ss = z * math.sqrt(4 * 2000 ** 2 + 11000 ** 2 * sL2)
        self.assertAlmostEqual(r["SS"], ss, places=3)
        self.assertAlmostEqual(r["ROP"], 44000 + ss, places=3)


class ReordenSistemaTest(BaseTest):
    def test_plazo_sale_de_las_ordenes_de_compra(self):
        from apps.catalogo.models import Proveedor

        cem = self.ins["CEM"]
        prov = Proveedor.objects.get(codigo="CEM-01")
        for k, plazo in enumerate([2, 4]):
            oc = OrdenCompra.objects.create(codigo=f"OC-T{k}", insumo=cem, proveedor=prov, cantidad=27500,
                                            fecha_pedido=self.dias(-10 + k))
            inv.registrar_ingreso(cem, 27500, proveedor=prov, fecha=oc.fecha_pedido + timedelta(days=plazo), orden_compra=oc)
        oc.refresh_from_db()
        self.assertEqual(oc.estado, OrdenCompra.RECIBIDA)
        self.assertEqual(oc.plazo_dias, 4)
        for d in (3, 2, 1):  # días completos (el día en curso no cuenta: corrección BUG-10)
            inv.consumir(cem, 5650, fecha=inv.momento(self.dias(-d), 10))
        datos = inv.punto_reorden_insumo(cem)
        self.assertAlmostEqual(datos["L"], 3.0)          # media de 2 y 4 días
        self.assertIn("órdenes de compra", datos["origen_L"])
        self.assertGreater(datos["ROP"], 0)
