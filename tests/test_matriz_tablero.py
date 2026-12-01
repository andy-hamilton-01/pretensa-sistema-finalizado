"""Matriz de pruebas — Tablero de indicadores de gestión (Capítulo V, apartado 5.2.1.6; Tabla 5.14)."""
from datetime import datetime, time, timedelta
from decimal import Decimal
from io import BytesIO

from django.urls import reverse
from django.utils import timezone

from apps.inventario import servicios as inv
from apps.pedidos import servicios as ped
from apps.pedidos.models import Cliente, LineaPedido, Pedido
from apps.produccion import servicios as prod
from apps.produccion.models import Corrida, EventoCambio, MuestreoCuadrilla, VentaMensual
from apps.reportes import tablero as tab

from .matriz import MatrizTest


class HU31TableroTest(MatrizTest):
    def ind(self, numero):
        return next(i for i in tab.INDICADORES if i.numero == numero)

    def test_01_trece_indicadores(self):
        """CP-HU31-01 | Comportamiento de la interfaz | Caja negra
        Los 13 indicadores de la Tabla 5.14 con su línea base, meta y frecuencia
        Entrada: gerencia abre el tablero
        Esperado: 13 indicadores en 6 componentes; p. ej. aprovechamiento 98,7 → 98,9 % mensual y cambios 40,9 → 63,7 % quincenal"""
        self.entrar("gerencia")
        r = self.client.get(reverse("reportes:tablero"))
        filas = r.context["d"]["filas"]
        self.assertEqual([f["ind"].numero for f in filas], list(range(1, 14)))
        self.assertEqual((self.ind(1).linea_base, self.ind(1).meta_texto), ("98,7 %", "98,9 %"))
        self.assertEqual((self.ind(3).frecuencia, self.ind(3).meta), ("Quincenal", 63.7))
        self.assertEqual(self.ind(6).tipo, "control")
        self.assertEqual({self.ind(7).tipo, self.ind(8).tipo}, {"alerta"})
        self.assertContains(r, "Línea base 2025")

    def test_02_semaforo(self):
        """CP-HU31-02 | Precisión del algoritmo | Unitaria
        Regla del semáforo
        Entrada: cumplimiento de la vigueta (meta 95 %) con 96, 86 y 85; fracción evitable (meta ≤ 3,6 %) con 3,9 y 4,0;
        señal de rastreo 3,9 y −4,1; utilización 47 % y 105 %
        Esperado: verde/amarillo/rojo; amarillo/rojo; verde/rojo; control/rojo; sin dato en gris"""
        s = tab.semaforo
        self.assertEqual([s(self.ind(10), v) for v in (96, 86, 85)], ["verde", "amarillo", "rojo"])
        self.assertEqual([s(self.ind(2), v) for v in (3.9, 4.0)], ["amarillo", "rojo"])
        self.assertEqual([s(self.ind(7), v) for v in (3.9, -4.1)], ["verde", "rojo"])
        self.assertEqual([s(self.ind(6), v) for v in (47, 105)], ["control", "rojo"])
        self.assertEqual(s(self.ind(8), 1.2, 1.67), "rojo")
        self.assertEqual(s(self.ind(1), None), "sin_dato")

    def test_03_indicadores_de_produccion(self):
        """CP-HU31-03 | Precisión del algoritmo | Integración
        Indicadores 1, 2, 4, 5 y 6 con registros del mes
        Entrada: VP2 cerrada (105,6 m/hilera, remanente 59,4 m, mínimo 1,70); cambio de máquina de 30 min; muestreo 115/210
        Esperado: aprovechamiento 1478,4/(1478,4+831,6) = 64,0 %; evitable 807,8/831,6 = 97,1 %; 30 min; 54,8 %;
        utilización = 1 / (días hábiles × 3)"""
        from apps.catalogo.calendario import habiles_del_mes

        self.stock_mp()
        prod.cerrar_corrida(self.corrida("VP2", 4), {}, Decimal("59.4"))
        fin = timezone.make_aware(datetime.combine(self.hoy, time(10)))
        EventoCambio.objects.create(pista=self.pistas[1], tipo=EventoCambio.MAQUINA, tipo_cambio="v_e",
                                    inicio=fin - timedelta(minutes=30), fin=fin)
        MuestreoCuadrilla.objects.create(fecha=self.hoy, minutos_operacion=115, minutos_totales=210)
        v = tab.calcular_mes(self.hoy.year, self.hoy.month)
        self.assertEqual((round(v[1], 1), round(v[2], 1), v[4], round(v[5], 1)), (64.0, 97.1, 30.0, 54.8))
        self.assertAlmostEqual(v[6], 100 / (habiles_del_mes(self.hoy.year, self.hoy.month) * 3), places=6)

    def test_04_alerta_senal_y_cobertura(self):
        """CP-HU31-04 | Precisión del algoritmo | Integración
        Indicadores de alerta: señal de rastreo y cobertura de cemento y acero
        Entrada: venta de septiembre de 2026 = 18.200 ml; cemento con saldo de un día de consumo programado
        Esperado: en septiembre de 2026 la señal (−4,09) aparece en rojo con aviso; la cobertura menor que el plazo, en rojo"""
        VentaMensual.objects.create(anio=2026, mes=9, ml=Decimal("18200"))
        d = tab.tablero_gestion(2026, 9)
        senal = next(f for f in d["filas"] if f["ind"].numero == 7)
        self.assertEqual((round(senal["valor"], 2), senal["estado"], senal["aviso"]), (-4.09, "rojo", True))
        inv.clasificar_abc(guardar=True)
        c = self.corrida("VP2", 4, fecha=self.hoy)
        consumo = prod.consumo_de_corrida(c)[0]
        for ins in (self.ins["CEM"], self.ins["ACE"]):
            inv.registrar_ingreso(ins, consumo[ins] / 2)  # medio día de consumo programado
        d = tab.tablero_gestion(self.hoy.year, self.hoy.month)
        cobertura = next(f for f in d["filas"] if f["ind"].numero == 8)
        self.assertEqual(cobertura["estado"], "rojo")
        self.assertIn(cobertura, d["avisos"])

    def test_05_indicadores_de_pedidos_e_inventario(self):
        """CP-HU31-05 | Precisión del algoritmo | Integración
        Indicadores 9 a 12
        Entrada: conteo de cemento 980 con 1.000 en el sistema; vigueta despachada a tiempo y premoldeado atrasado;
        un pedido sin fecha comprometida de tres
        Esperado: diferencia 2,0 % (verde); vigueta 100 %; premoldeados 0 %; con fecha 66,7 %"""
        inv.registrar_ingreso(self.ins["CEM"], 1000)
        inv.ajustar_por_conteo(self.ins["CEM"], 980)
        cli = Cliente.objects.create(codigo="CLI-0531")
        inv.entrada_pt(self.prod["VP1"], "3.00", 14, "F1")
        inv.entrada_pt(self.prod["LH 16/60"], "4.33", 20, "F1")
        for codigo, prod_, lon, cant, comp in (("SO907001", "VP1", "3.00", 14, 0), ("SO907002", "LH 16/60", "4.33", 20, -2)):
            p = Pedido.objects.create(codigo=codigo, cliente=cli, fecha_confirmacion=self.hoy, fecha_solicitada=self.hoy,
                                      fecha_comprometida=self.hoy + timedelta(days=comp))
            l = LineaPedido.objects.create(pedido=p, producto=self.prod[prod_], longitud_m=Decimal(lon), cantidad=cant,
                                           atender_de_stock=True)
            self.reservado(p)
            ped.registrar_despacho(p, {l.pk: cant}, fecha=self.hoy)
        Pedido.objects.create(codigo="SO907003", cliente=cli, fecha_solicitada=self.hoy)
        v = tab.calcular_mes(self.hoy.year, self.hoy.month)
        self.assertEqual((round(v[9], 1), v[10], v[11], round(v[12], 1)), (2.0, 100.0, 0.0, 66.7))
        self.assertEqual(tab.semaforo(self.ind(9), v[9]), "verde")

    def test_06_transcripcion_manual(self):
        """CP-HU31-06 | Precisión del algoritmo | Unitaria
        Indicador 13: horas de transcripción
        Entrada: año con corridas registradas en el sistema (origen «sistema»)
        Esperado: 0 h (registro en origen); un año importado del Excel equivale a 104 h"""
        self.stock_mp()
        prod.cerrar_corrida(self.corrida("VP2", 4), {}, Decimal("59.4"))
        self.assertEqual(tab._i13(self.hoy.year), 0.0)
        Corrida.objects.update(origen="historico_2025")
        self.assertAlmostEqual(tab._i13(self.hoy.year), 104 / 468, places=6)

    def test_07_vista_por_area(self):
        """CP-HU31-07 | Validación de entrada | Caja negra
        Cada área ve sus indicadores; gerencia y consulta, el tablero completo
        Entrada: comercial, almacén y pista abren el tablero; pista intenta abrir la línea base
        Esperado: comercial 10–12; almacén 8–9; pista 3–5; la línea base es 403 para pista"""
        esperado = {"comercial": [10, 11, 12], "almacen": [8, 9], "pista": [3, 4, 5], "consulta": list(range(1, 14))}
        for usuario, numeros in esperado.items():
            with self.subTest(usuario=usuario):
                self.entrar(usuario)
                r = self.client.get(reverse("reportes:tablero"))
                self.assertEqual([f["ind"].numero for f in r.context["d"]["filas"]], numeros)
                self.client.logout()
        self.entrar("pista")
        self.assertEqual(self.client.get(reverse("reportes:linea_base")).status_code, 403)

    def test_08_evolucion_y_exportacion(self):
        """CP-HU31-08 | Comportamiento de la interfaz | Caja negra
        Evolución de 12 meses y reporte mensual exportable
        Entrada: mes 2026-09; exportar; luego un mes mal escrito
        Esperado: 12 etiquetas (Oct 25 … Sep 26); el .xlsx trae los 13 indicadores con sus 12 meses; el mes inválido no rompe la página"""
        from openpyxl import load_workbook

        self.entrar("gerencia")
        r = self.client.get(reverse("reportes:tablero"), {"mes": "2026-09"})
        self.assertEqual(r.context["d"]["etiquetas"][0], "Oct 25")
        self.assertEqual(len(r.context["d"]["etiquetas"]), 12)
        self.assertTrue(all(len(f["serie"]) == 12 for f in r.context["d"]["filas"]))
        r = self.client.get(reverse("reportes:tablero"), {"mes": "2026-09", "exportar": "xlsx"})
        hoja = load_workbook(BytesIO(r.content))["Indicadores"]
        self.assertEqual(hoja.max_row, 14)
        self.assertEqual(hoja.max_column, 22)
        self.assertContains(self.sin_error_servidor(self.client.get(reverse("reportes:tablero"), {"mes": "2026-13"})),
                            "no es válido")
