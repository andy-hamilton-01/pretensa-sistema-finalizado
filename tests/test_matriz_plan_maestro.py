"""Matriz de pruebas — Plan maestro del Capítulo V (apartado 5.2.1.1).

Oráculos: Tabla 5.1 (promedio móvil de dos meses), Tabla 5.2 (índices y pronóstico),
Tabla 5.3 (programa maestro y capacidad) y Tabla 5.4 (requerimiento de materiales).
Los valores publicados están redondeados; se comparan con la precisión con que se publican.
"""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from apps.catalogo.calendario import habiles_del_mes
from apps.catalogo.models import CapacidadPlanta, Parametro
from apps.inventario import servicios as inv
from apps.optimizacion import maestro, pronostico
from apps.produccion import planificacion as plan
from apps.produccion.models import VentaMensual

from .matriz import MatrizTest

VENTAS_2025 = [83401, 76885, 68488, 59002, 74507, 46706, 62925, 44189, 50817, 59332, 62811, 78521]
TABLA_5_2 = {  # mes: (índice, suavizado, pronóstico)
    1: (1.304, 1.244, 79602), 2: (1.202, 1.192, 76258), 3: (1.071, 1.065, 68125), 4: (0.922, 1.053, 67332),
    5: (1.165, 0.939, 60072), 6: (0.730, 0.960, 61379), 7: (0.984, 0.802, 51273), 8: (0.691, 0.823, 52644),
    9: (0.794, 0.804, 51446), 10: (0.928, 0.901, 57653), 11: (0.982, 1.046, 66888), 12: (1.228, 1.171, 74911)}
TABLA_5_3 = [  # días, corridas, producción, viguetera %, extrusora %, pistas %
    (27, 36, 81819, 44.4, 13.6, 24.9), (24, 34, 77274, 47.2, 15.3, 26.8), (26, 30, 68183, 38.5, 14.1, 22.5),
    (26, 30, 68183, 38.5, 14.1, 22.5), (26, 27, 61365, 34.6, 14.1, 20.9), (26, 28, 63637, 35.9, 14.1, 21.4),
    (27, 23, 52273, 28.4, 13.6, 18.0), (26, 24, 54546, 30.8, 14.1, 19.2), (26, 23, 52273, 29.5, 14.1, 18.7),
    (27, 26, 59092, 32.1, 13.6, 19.6), (25, 30, 68183, 40.0, 14.7, 23.4), (27, 33, 75001, 40.7, 13.6, 23.3),
    (26, 36, 81819, 46.2, 14.1, 25.8), (24, 34, 77274, 47.2, 15.3, 26.8), (27, 30, 68183, 37.0, 13.6, 21.7)]


class HU25PronosticoTest(MatrizTest):
    def test_01_tabla_5_2(self):
        """CP-HU25-01 | Precisión del algoritmo | Unitaria
        Oráculo Tabla 5.2: índices estacionales y pronóstico por descomposición
        Entrada: las doce ventas mensuales de vigueta de 2025
        Esperado: nivel 63.965 ml; índices, suavizados (3 decimales) y pronósticos (±1 ml) de la tabla; total 767.583"""
        m = pronostico.descomposicion(VENTAS_2025)
        self.assertAlmostEqual(m["nivel"], 63965, delta=1)
        for mes, (indice, suavizado, valor) in TABLA_5_2.items():
            with self.subTest(mes=mes):
                self.assertEqual(round(m["indices"][mes - 1], 3), indice)
                self.assertEqual(round(m["suavizados"][mes - 1], 3), suavizado)
                self.assertAlmostEqual(m["pronostico"][mes - 1], valor, delta=1)
        self.assertAlmostEqual(sum(m["suavizados"]), 12, places=9)
        self.assertAlmostEqual(sum(m["pronostico"]), 767583, delta=1)
        self.assertEqual(round(pronostico.error_ajuste(VENTAS_2025, m)["MAPE"], 1), 10.3)

    def test_02_tabla_5_1_y_stock_de_seguridad(self):
        """CP-HU25-02 | Precisión del algoritmo | Unitaria
        Oráculo Tabla 5.1 (promedio móvil de dos meses, abril a diciembre) y stock de seguridad
        Entrada: ventas 2025
        Esperado: MAD 10.799 ml, error 18,7 %, señal 0,28; RMSE 12.180; SS = 1,65 × 12.180 ≈ 20.100 ml"""
        ss, pm2 = pronostico.stock_seguridad_vigueta(VENTAS_2025)
        self.assertAlmostEqual(pm2["MAD"], 10799, delta=1)
        self.assertEqual(round(pm2["MAPE"], 1), 18.7)
        self.assertEqual(round(pm2["TS"], 2), 0.28)
        self.assertAlmostEqual(pm2["RMSE"], 12180, delta=1)
        self.assertAlmostEqual(ss, 20100, delta=10)

    def test_03_senal_de_rastreo_septiembre_2026(self):
        """CP-HU25-03 | Precisión del algoritmo | Integración
        Señal de rastreo con el dato real de septiembre de 2026
        Entrada: venta registrada de septiembre de 2026 = 18.200 ml (8 corridas) frente a 51.446 pronosticados
        Esperado: error −33.246 ml; señal ≈ −4,09, fuera de ±4; aviso «revisar el nivel del pronóstico» a gerencia"""
        VentaMensual.objects.create(anio=2026, mes=9, ml=Decimal("18200"))
        seg = plan.seguimiento()
        fila = seg["filas"][0]
        self.assertAlmostEqual(fila["error"], -33246, delta=1)
        self.assertAlmostEqual(fila["TS"], -4.09, delta=0.01)
        self.assertTrue(seg["alerta"])
        self.entrar("gerencia")
        r = self.client.get(reverse("produccion:maestro"))
        self.assertContains(r, "Revise el nivel del pronóstico")
        self.assertContains(self.client.get(reverse("inicio")), "Señal de rastreo")

    def test_04_senal_dentro_del_limite(self):
        """CP-HU25-04 | Precisión del algoritmo | Unitaria
        Señal de rastreo sin desvío
        Entrada: venta registrada igual al pronóstico ± 5 %
        Esperado: la señal queda dentro de ±4 y no hay aviso"""
        VentaMensual.objects.create(anio=2026, mes=1, ml=Decimal("83000"))
        VentaMensual.objects.create(anio=2026, mes=2, ml=Decimal("73000"))
        self.assertFalse(plan.seguimiento()["alerta"])

    def test_05_ventas_incompletas_o_invalidas(self):
        """CP-HU25-05 | Validación de entrada | Caja negra
        Datos de venta inválidos
        Entrada: mes 13; venta negativa; año base con un mes faltante
        Esperado: el formulario rechaza los dos primeros; sin los doce meses la página avisa sin error del servidor"""
        self.entrar("gerencia")
        url = reverse("produccion:maestro")
        for datos in ({"venta": "1", "anio": "2026", "mes": "13", "ml": "100"},
                      {"venta": "1", "anio": "2026", "mes": "5", "ml": "-1"}):
            with self.subTest(datos=datos):
                self.sin_error_servidor(self.client.post(url, datos))
        self.assertFalse(VentaMensual.objects.filter(anio=2026).exists())
        VentaMensual.objects.filter(anio=2025, mes=6).delete()
        r = self.sin_error_servidor(self.client.get(url))
        self.assertContains(r, "Faltan las ventas de junio de 2025")

    def test_06_venta_desde_despachos(self):
        """CP-HU25-06 | Integridad de datos | Integración
        La venta del mes se calcula con los despachos de vigueta
        Entrada: 20 piezas de VP2 4,50 m despachadas este mes; registro sin metros
        Esperado: venta del mes = 90 ml con origen «Despachos del sistema»"""
        from django.utils import timezone

        inv.entrada_pt(self.prod["VP2"], "4.50", 20, "F1")
        inv.salida_pt(self.prod["VP2"], "4.50", 20)
        hoy = timezone.localdate()
        self.entrar("gerencia")
        self.client.post(reverse("produccion:maestro"), {"venta": "1", "anio": hoy.year, "mes": hoy.month, "ml": ""})
        v = VentaMensual.objects.get(anio=hoy.year, mes=hoy.month)
        self.assertEqual((v.ml, v.origen), (Decimal("90.00"), VentaMensual.SISTEMA))


class HU26ProgramaMaestroTest(MatrizTest):
    def test_01_tabla_5_3(self):
        """CP-HU26-01 | Precisión del algoritmo | Integración
        Oráculo Tabla 5.3: programa maestro de enero de 2026 a marzo de 2027
        Entrada: pronóstico de la Tabla 5.2; 2.272,75 ml por corrida; 11 corridas de premoldeado; 3 corridas/día por máquina
        Esperado: días hábiles, corridas, producción (±1 ml) y utilizaciones de cada mes; 444 corridas, 390 días, 37,9/14,1/22,3 %"""
        pm = plan.programa_maestro((2026, 1), 15)
        for fila, (dias, corr, ml, vig, ext, pis) in zip(pm["filas"], TABLA_5_3):
            with self.subTest(mes=fila["nombre"]):
                self.assertEqual((fila["dias"], fila["corridas_vigueta"]), (dias, corr))
                self.assertAlmostEqual(fila["produccion_ml"], ml, delta=1)
                self.assertEqual((round(fila["util_viguetera"], 1), round(fila["util_extrusora"], 1),
                                  round(fila["ocup_pistas"], 1)), (vig, ext, pis))
                self.assertFalse(fila["sin_capacidad"])
        t = pm["totales"]
        self.assertEqual((t["dias"], t["corridas_vigueta"]), (390, 444))
        self.assertAlmostEqual(t["produccion_ml"], 1009105, delta=5)
        self.assertEqual((round(t["util_viguetera"], 1), round(t["util_extrusora"], 1), round(t["ocup_pistas"], 1)),
                         (37.9, 14.1, 22.3))

    def test_02_tabla_5_4(self):
        """CP-HU26-02 | Precisión del algoritmo | Integración
        Oráculo Tabla 5.4: requerimiento bruto de materiales de la vigueta
        Entrada: 444 corridas; 16,7 m³ por corrida; 357 kg de cemento, 0,87 m³ de arena y 0,55 de grava por m³; 0,578 kg de acero por ml
        Esperado: enero 2026 601 m³, 214,6 t, 523 m³, 331 m³, 47,3 t; total 7.415 m³, 2.647,1 t, 6.451, 4.078 y 583,3 t"""
        pm = plan.programa_maestro((2026, 1), 15)
        ene = pm["filas"][0]["materiales"]
        self.assertEqual((round(ene["hormigon_m3"]), round(ene["CEM"] / 1000, 1), round(ene["ARE"]), round(ene["GRA"]),
                          round(ene["acero_kg"] / 1000, 1)), (601, 214.6, 523, 331, 47.3))
        tot = pm["totales"]["materiales"]
        self.assertEqual((round(tot["hormigon_m3"]), round(tot["CEM"] / 1000, 1), round(tot["ARE"]), round(tot["GRA"]),
                          round(tot["acero_kg"] / 1000, 1)), (7415, 2647.1, 6451, 4078, 583.3))

    def test_03_capacidad_de_planta_1_por_dia(self):
        """CP-HU26-03 | Precisión del algoritmo | Integración
        Capacidad parametrizada: una corrida por día de toda la planta
        Entrada: CapacidadPlanta con 1 corrida/día de planta desde enero de 2026
        Esperado: todos los meses quedan «sin capacidad» (p. ej. enero: 47 corridas > 27); la pantalla lo advierte"""
        CapacidadPlanta.objects.update(vigente_hasta=date(2025, 12, 31))
        CapacidadPlanta.objects.create(corridas_dia_planta=1, corridas_dia_viguetera=3, corridas_dia_extrusora=3,
                                       vigente_desde=date(2026, 1, 1))
        pm = plan.programa_maestro((2026, 1), 15)
        self.assertEqual(pm["totales"]["meses_sin_capacidad"], 15)
        self.assertEqual((pm["filas"][0]["corridas_total"], pm["filas"][0]["capacidad_planta"]), (47, 27))
        self.assertIn("planta", pm["filas"][0]["sobrecarga"])
        self.entrar("gerencia")
        self.assertContains(self.client.get(reverse("produccion:maestro"), {"desde": "2026-01"}), "sin capacidad")

    def test_04_escenario_sin_cambiar_parametros(self):
        """CP-HU26-04 | Comportamiento de la interfaz | Caja negra
        Escenario de capacidad desde la pantalla
        Entrada: ?planta=1 con la capacidad vigente sin límite de planta; luego ?planta=abc
        Esperado: el escenario marca los meses sin capacidad sin modificar la capacidad guardada; el texto inválido se ignora"""
        self.entrar("gerencia")
        r = self.client.get(reverse("produccion:maestro"), {"planta": "1"})
        self.assertEqual(r.context["pm"]["totales"]["meses_sin_capacidad"], 15)
        self.assertIsNone(CapacidadPlanta.vigente(date(2026, 1, 1)).corridas_dia_planta)
        r = self.sin_error_servidor(self.client.get(reverse("produccion:maestro"), {"planta": "abc", "desde": "2026-99"}))
        self.assertEqual(r.context["pm"]["totales"]["meses_sin_capacidad"], 0)

    def test_05_registrar_capacidad(self):
        """CP-HU26-05 | Integridad de datos | Caja negra
        Registro de una nueva capacidad con vigencia
        Entrada: gerencia registra 1 corrida/día de planta desde el 01/12/2026; luego ambas máquinas en 0
        Esperado: la anterior se cierra el 30/11/2026 y rige la nueva; la segunda se rechaza"""
        self.entrar("gerencia")
        url = reverse("produccion:maestro")
        self.client.post(url, {"capacidad": "1", "corridas_dia_planta": "1", "corridas_dia_viguetera": "3",
                               "corridas_dia_extrusora": "3", "vigente_desde": "2026-12-01"})
        self.assertEqual(CapacidadPlanta.vigente(date(2026, 11, 30)).vigente_hasta, date(2026, 11, 30))
        self.assertEqual(CapacidadPlanta.vigente(date(2026, 12, 5)).corridas_dia_planta, 1)
        r = self.sin_error_servidor(self.client.post(url, {"capacidad": "1", "corridas_dia_viguetera": "0",
                                                           "corridas_dia_extrusora": "0", "vigente_desde": "2027-01-01"}))
        self.assertContains(r, "Al menos una máquina")
        self.assertEqual(CapacidadPlanta.objects.count(), 2)

    def test_06_capacidad_en_la_fecha_comprometida(self):
        """CP-HU26-06 | Precisión del algoritmo | Integración
        El límite de planta también rige la fecha comprometida
        Entrada: planta limitada a 1 corrida/día; una corrida de vigueta ya programada mañana; pedido de losa
        Esperado: la losa no puede vaciarse mañana: su vaciado pasa al día hábil siguiente"""
        from apps.catalogo.calendario import sumar_habiles
        from apps.pedidos import servicios as ped

        self.stock_mp()
        CapacidadPlanta.objects.update(corridas_dia_planta=1)
        manana = self.manana_habil()
        self.corrida("VP2", 4, fecha=manana)
        r = ped.promesa_entrega([{"producto": self.prod["LH 16/60"], "longitud": Decimal("4.33"), "cantidad": 40}], self.hoy)
        self.assertEqual(r["fecha"], sumar_habiles(sumar_habiles(manana, 1), 3))

    def test_07_rop_por_longitud(self):
        """CP-HU30-10 | Precisión del algoritmo | Integración
        Punto de reorden de la vigueta por longitud (apartado 5.2.1.4 d)
        Entrada: ventas de 300 ml de VP2 4,30 m y 100 ml de VP1 2,50 m; SS 20.100 ml
        Esperado: participaciones 75 % y 25 %; ROP = ⌈(demanda de 2 días hábiles + parte del SS) / longitud⌉"""
        import math

        from django.utils import timezone

        for prod_, lon, n in (("VP2", "4.30", 70), ("VP1", "2.50", 40)):
            inv.entrada_pt(self.prod[prod_], lon, n, "F1")
        inv.salida_pt(self.prod["VP2"], "4.30", 70)            # 301 ml
        inv.salida_pt(self.prod["VP1"], "2.50", 40)            # 100 ml
        rops, origen = plan.punto_reorden_pt()
        self.assertEqual(origen, "despachos de los últimos 365 días")
        hoy = timezone.localdate()
        d_total = plan.modelo()["pronostico"][hoy.month - 1] / habiles_del_mes(hoy.year, hoy.month)
        vp2 = rops[(self.prod["VP2"].pk, Decimal("4.30"))]
        parte = 301 / 401
        self.assertAlmostEqual(vp2["participacion"], parte, places=6)
        self.assertEqual(vp2["rop"], math.ceil((d_total * parte * 2 + 20100 * parte) / 4.30))
        fila = [f for f in inv.resumen_pt() if f["producto"] == self.prod["VP2"] and f["longitud"] == Decimal("4.30")][0]
        self.assertEqual((fila["saldo"], fila["alerta"]), (0, True))  # sin existencia: se controla igual
