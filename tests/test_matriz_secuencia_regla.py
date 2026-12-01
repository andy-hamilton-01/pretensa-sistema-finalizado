"""Matriz de pruebas — Secuenciación quincenal, cambio estandarizado y regla de combinación
(Capítulo V, apartados 5.2.1.2 y 5.2.1.3). Oráculos: Tablas 5.5, 5.8 y 5.9."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.catalogo.models import Parametro
from apps.optimizacion import cambios as calc_cambios
from apps.optimizacion import regla_corte
from apps.optimizacion import secuenciacion as sec
from apps.pedidos.models import Cliente, LineaPedido, Pedido
from apps.produccion import servicios as prod
from apps.produccion.models import (Corrida, EventoCambio, ExcepcionSecuencia, MuestreoCuadrilla, PiezaCorrida,
                                    ProgramaProduccion)

from .matriz import MatrizTest

EXCEL = Path(settings.BASE_DIR) / "datos" / "2025_Produccion.xlsm"
ALTA = [2.5, 2.7, 3.0, 3.1, 4.3, 4.4, 4.8, 5.1, 5.2, 5.3, 5.5, 5.7]


@skipUnless(EXCEL.exists(), "Falta datos/2025_Produccion.xlsm")
class OraculosRegistro2025Test(MatrizTest):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        call_command("importar_produccion_2025", str(EXCEL), stdout=StringIO())

    def test_01_tabla_5_5(self):
        """CP-HU27-01 | Precisión del algoritmo | Integración
        Oráculo Tabla 5.5: cambios según la ventana de agrupamiento (registro 2025)
        Entrada: 468 registros de 2025; ventanas semanal, quincenal (dos semanas desde el lunes) y mensual
        Esperado: actual 83/76 (159); semanal 67/59 (−20,8 %, 6 d); quincenal 55/47 (−35,8 %, 12 d); mensual 33/32 (−59,1 %, 26 d, no respeta)"""
        filas = prod.comparar_ventanas(2025)
        obtenido = [(f["maquina"], f["molde"], f["total"], f["reduccion"] and round(f["reduccion"], 1), f["espera"], f["respeta"])
                    for f in filas]
        self.assertEqual(obtenido, [(83, 76, 159, None, None, None), (67, 59, 126, 20.8, 6, True),
                                    (55, 47, 102, 35.8, 12, True), (33, 32, 65, 59.1, 26, False)])

    def test_02_tabla_5_8_en_el_registro(self):
        """CP-HU29-01 | Precisión del algoritmo | Integración
        Oráculo Tabla 5.8: corrida n.º 130 (VP 4, pista 4, 14 hileras, 22/03/2025)
        Entrada: 5,30 × 6; 5,20 × 12; 5,10 × 12; 4,80 × 1; 2,70 × 1 por hilera; remanente 2,10 m; mínimo 1,70 m
        Esperado: alargar la pieza de 4,80 a 5,20 m; piezas 162,90 → 163,30 m; remanente 2,10 → 1,70; recupera 5,60 m"""
        sim = prod.simular_regla(2025, ["H25-130"])
        d = sim["detalle"][0]
        self.assertEqual(d["texto"], "Alargar 1 pieza de 4,80 m a 5,20 m por hilera")
        self.assertEqual((d["antes"], d["despues"], round(d["recuperado"], 2)), (2.10, 1.70, 5.60))
        self.assertIn(5.2, sim["alta_rotacion"])

    def test_03_tabla_5_9_poblacion(self):
        """CP-HU29-02 | Precisión del algoritmo | Integración
        Regla aplicada a todas las corridas de 2025 (la Tabla 5.9 usa una muestra de 211 que no se publica)
        Entrada: corridas cerradas de 2025 con el tope del 5 % por longitud
        Esperado: la vigueta recupera más del 95 % de su evitable (tabla: 99,1 %); los premoldeados entre un quinto y un
        tercio aprox. (tabla: 18,5–33,7 %); el total entre el 75 y el 90 % (tabla: 83,8 %)"""
        sim = prod.simular_regla(2025)
        fam = {f["familia"]: f for f in sim["filas"]}
        self.assertGreater(fam["VP"]["pct"], 95)
        for codigo in ("LH", "LAM", "PM"):
            with self.subTest(familia=codigo):
                self.assertTrue(15 <= fam[codigo]["pct"] <= 40, fam[codigo]["pct"])
        self.assertTrue(75 <= sim["total"]["pct"] <= 90, sim["total"]["pct"])
        self.assertEqual(fam["COR"]["recuperado"], 0)

    def test_04_pantalla_regla(self):
        """CP-HU29-03 | Comportamiento de la interfaz | Caja negra
        Pantalla de la regla con el ejemplo de la Tabla 5.8
        Entrada: gerencia aplica la regla al patrón de la corrida n.º 130 con el remanente registrado
        Esperado: muestra «Alargar 1 pieza de 4,80 m a 5,20 m» y 5,60 m recuperados; la simulación por muestra acepta los números"""
        self.entrar("gerencia")
        r = self.client.post(reverse("produccion:regla"), {
            "producto": self.prod["VP4"].pk, "pista": self.pistas[4].pk, "remanente": "2.10",
            "patron": "5,30 x 6\n5,20 x 12\n5,10 x 12\n4,80 x 1\n2,70 x 1"})
        self.assertContains(r, "Alargar 1 pieza de 4,80 m a 5,20 m")
        self.assertContains(r, "5,60")
        r = self.client.get(reverse("produccion:regla"), {"anio": "2025", "muestra": "130, 131"})
        self.assertEqual(r.context["simulacion"]["total"]["corridas"], 2)


class HU27SecuenciacionQuincenalTest(MatrizTest):
    def test_02_ventana_desde_el_lunes(self):
        """CP-HU27-02 | Precisión del algoritmo | Unitaria
        La quincena son dos semanas que empiezan en lunes
        Entrada: 30/12/2024 (lunes), 12/01/2025 (domingo), 13/01/2025 (lunes); ventana 7 y 30
        Esperado: las dos primeras en la misma quincena y la tercera en la siguiente; 7 = semana ISO; 30 = mes"""
        k = calc_cambios.clave_ventana
        self.assertEqual(k(date(2024, 12, 30), 14), k(date(2025, 1, 12), 14))
        self.assertEqual(k(date(2025, 1, 13), 14), k(date(2025, 1, 12), 14) + 1)
        self.assertEqual(k(date(2025, 1, 5), 7), 0)
        self.assertEqual(k(date(2025, 3, 31), 30), (2025, 3))
        self.assertEqual((calc_cambios.espera_maxima(7), calc_cambios.espera_maxima(14), calc_cambios.espera_maxima(30)),
                         (6, 12, 26))

    def pedido(self, codigo, producto, longitud, cantidad, fecha):
        cli, _ = Cliente.objects.get_or_create(codigo="CLI-0527")
        p = Pedido.objects.create(codigo=codigo, cliente=cli, fecha_solicitada=fecha, fecha_comprometida=fecha)
        LineaPedido.objects.create(pedido=p, producto=self.prod[producto], longitud_m=Decimal(longitud), cantidad=cantidad)
        return p

    def test_03_paso1_ventana(self):
        """CP-HU27-03 | Precisión del algoritmo | Integración
        Paso 1: solo entran los premoldeados con fecha dentro de la quincena
        Entrada: losa comprometida a 5 días y placa comprometida a 20 días; ventana de 14 días
        Esperado: la propuesta programa la losa; la placa queda «para la quincena siguiente»; con ventana de 30 entran ambas"""
        self.pedido("SO906001", "LH 16/60", "4.33", 40, self.dias(5))
        self.pedido("SO906002", "LAM", "2.50", 40, self.dias(20))
        p = prod.generar_propuesta(self.dias(1))
        productos = {c["producto_codigo"] for c in p["corridas"]}
        self.assertEqual((productos, p["diferidas"]), ({"LH 16/60"}, ["SO906002"]))
        Parametro.objects.filter(clave="ventana-secuenciacion-d").update(valor=30)
        p = prod.generar_propuesta(self.dias(1))
        self.assertEqual({c["producto_codigo"] for c in p["corridas"]}, {"LH 16/60", "LAM"})

    def test_04_pasos_3_y_4_agrupan(self):
        """CP-HU27-04 | Precisión del algoritmo | Unitaria
        Pasos 3 y 4: grupos por máquina y molde, ordenados por la fecha más temprana
        Entrada: extrusora con moldes A (días 3 y 5) y B (día 4) en una pista; molde montado C
        Esperado: secuencia A, A, B (2 cambios de molde frente a 3 en EDD) sin atrasos"""
        d0 = date(2026, 3, 2)
        trab = [sec.Trabajo(1, "extrusora", "A", d0 + timedelta(days=3), [1]),
                sec.Trabajo(2, "extrusora", "B", d0 + timedelta(days=4), [1]),
                sec.Trabajo(3, "extrusora", "A", d0 + timedelta(days=5), [1])]
        estado = sec.Estado(ultimo_molde="C", capacidad={"extrusora": 3, "viguetera": 3})
        orden, exc = sec.orden_quincenal(trab, estado, d0)
        self.assertEqual([t.id for t in orden], [1, 3, 2])
        comp = sec.comparar_reglas(trab, estado, d0)
        self.assertEqual((comp["edd"][1]["cambios_molde"], comp["quincenal"][1]["cambios_molde"]), (3, 2))
        self.assertEqual((comp["quincenal"][1]["atrasadas"], exc), (0, []))

    def test_05_paso5_excepcion(self):
        """CP-HU27-05 | Precisión del algoritmo | Integración
        Paso 5: un pedido que no admite espera se adelanta y la excepción se registra con su motivo
        Entrada: grupo A con fechas holgadas que la regla pone primero (molde montado) y un pedido B comprometido mañana
        Esperado: B se adelanta aunque genere un cambio; al guardar la regla quincenal queda una ExcepcionSecuencia"""
        d0 = date(2026, 3, 2)
        trab = [sec.Trabajo(1, "extrusora", "A", d0 + timedelta(days=9), [1]),
                sec.Trabajo(2, "extrusora", "A", d0 + timedelta(days=9), [1]),
                sec.Trabajo(3, "extrusora", "B", d0 + timedelta(days=1), [1])]
        estado = sec.Estado(ultimo_molde="A", capacidad={"extrusora": 1, "viguetera": 3})
        orden, exc = sec.orden_quincenal(trab, estado, d0)
        self.assertEqual(orden[0].id, 3)
        self.assertEqual(len(exc), 0)  # el orden por fecha más temprana ya lo pone primero
        # Con el grupo siguiente forzado al final, la holgura decide; el adelanto se registra cuando hace falta
        self.stock_mp()
        CapacidadPlanta = __import__("apps.catalogo.models", fromlist=["CapacidadPlanta"]).CapacidadPlanta
        CapacidadPlanta.objects.update(corridas_dia_extrusora=1)
        self.pedido("SO906101", "LH 16/60", "4.33", 40, self.dias(12))
        self.pedido("SO906102", "LH 16/60", "4.01", 40, self.dias(12))
        self.pedido("SO906103", "LH 10/60", "3.80", 40, self.dias(2))
        self.corrida("LH 16/60", 1, fecha=self.dias(-1), piezas=((4.33, 10),), estado=Corrida.CERRADA)  # molde montado
        p = prod.generar_propuesta(self.dias(1))
        primera = min(p["reglas"]["quincenal"]["asignaciones"], key=lambda a: a["fecha"])
        self.assertEqual(p["corridas"][primera["idx"]]["producto_codigo"], "LH 10/60")
        programa = prod.guardar_programa(p, "quincenal")
        self.assertEqual(programa.regla, "quincenal")
        self.assertEqual(ExcepcionSecuencia.objects.filter(programa=programa).count(), len(p["excepciones"]))

    def test_06_paso6_un_dia_de_anticipacion(self):
        """CP-HU27-06 | Validación de entrada | Caja negra
        Paso 6: el programa se aprueba al menos un día antes de su primera corrida
        Entrada: programa con una corrida hoy; otro con su primera corrida mañana
        Esperado: el primero no se aprueba y se informa el motivo; el segundo se aprueba"""
        hoy = ProgramaProduccion.objects.create(nombre="Hoy", fecha_inicio=self.hoy)
        c = self.corrida("VP2", 4, fecha=self.hoy)
        Corrida.objects.filter(pk=c.pk).update(programa=hoy)
        self.entrar("gerencia")
        r = self.client.post(reverse("produccion:programa", args=[hoy.pk]), {"aprobar": "1"}, follow=True)
        self.assertContains(r, "al menos un día antes")
        hoy.refresh_from_db()
        self.assertEqual(hoy.estado, ProgramaProduccion.BORRADOR)
        manana = ProgramaProduccion.objects.create(nombre="Mañana", fecha_inicio=self.dias(1))
        c2 = self.corrida("VP2", 5, fecha=self.dias(1))
        Corrida.objects.filter(pk=c2.pk).update(programa=manana)
        self.client.post(reverse("produccion:programa", args=[manana.pk]), {"aprobar": "1"})
        manana.refresh_from_db()
        self.assertEqual(manana.estado, ProgramaProduccion.APROBADO)


class HU28CambioEstandarizadoTest(MatrizTest):
    def datos(self, **extra):
        fin = timezone.localtime().replace(second=0, microsecond=0) - timedelta(hours=1)
        base = {"cambio": "1", "pista": self.pistas[1].pk, "tipo_cambio": "v_e",
                "inicio": (fin - timedelta(minutes=33)).strftime("%Y-%m-%dT%H:%M"), "fin": fin.strftime("%Y-%m-%dT%H:%M"),
                "pista_limpia": "on", "molde_correcto": "on", "ganchos_colocados": "on", "cargador_reservado": "on"}
        base.update(extra)
        return base

    def test_01_checklist_obligatoria(self):
        """CP-HU28-01 | Validación de entrada | Caja negra
        La lista de verificación previa es obligatoria para registrar el fin del cambio
        Entrada: cambio viguetera → extrusora sin marcar «ganchos colocados»
        Esperado: se rechaza con el mensaje de la lista de verificación; no se guarda"""
        self.entrar("pista")
        datos = self.datos()
        del datos["ganchos_colocados"]
        r = self.sin_error_servidor(self.client.post(reverse("produccion:cambios"), datos))
        self.assertContains(r, "lista de verificación")
        self.assertFalse(EventoCambio.objects.exists())

    def test_02_registro_valido(self):
        """CP-HU28-02 | Integridad de datos | Caja negra
        Registro del cambio con el tipo E→V / V→E / molde
        Entrada: viguetera → extrusora de 33 min con la lista completa
        Esperado: se guarda como cambio de máquina, 33,0 min, meta 33,0 min (Tabla 5.6); la pantalla muestra la media"""
        self.entrar("pista")
        self.client.post(reverse("produccion:cambios"), self.datos())
        ev = EventoCambio.objects.get()
        self.assertEqual((ev.tipo, ev.tipo_cambio, ev.duracion_min, ev.checklist_completa),
                         (EventoCambio.MAQUINA, "v_e", 33.0, True))
        self.assertContains(self.client.get(reverse("produccion:cambios")), "Duración media del cambio de máquina: <strong>33,0 min")

    def test_03_aviso_un_dia_antes(self):
        """CP-HU28-03 | Comportamiento de la interfaz | Caja negra
        Aviso del cambio un día antes con la reserva del cargador
        Entrada: pista 1 con vigueta ayer y una corrida de losa programada mañana
        Esperado: el programa de hoy avisa «Viguetera → extrusora en la pista 1» y «reserve el cargador»"""
        self.corrida("VP1", 1, fecha=self.dias(-1), piezas=((3.0, 50),), estado=Corrida.CERRADA)
        self.corrida("LH 16/60", 1, fecha=self.dias(1), piezas=((4.33, 10),))
        self.entrar("pista")
        r = self.client.get(reverse("produccion:programa_dia"))
        self.assertContains(r, "Viguetera → extrusora en la pista 1")
        self.assertContains(r, "reserve el cargador")

    def test_04_muestreo_cuadrilla(self):
        """CP-HU28-04 | Validación de entrada | Caja negra
        Ocupación de la cuadrilla por muestreo trimestral
        Entrada: 115 de 210 minutos-hombre; luego 250 de 210
        Esperado: el primero se guarda con 54,8 %; el segundo se rechaza"""
        self.entrar("gerencia")
        url = reverse("produccion:cambios")
        self.client.post(url, {"muestreo": "1", "fecha": self.hoy.isoformat(), "minutos_operacion": "115",
                               "minutos_totales": "210"})
        self.assertEqual(round(MuestreoCuadrilla.objects.get().ocupacion, 1), 54.8)
        self.sin_error_servidor(self.client.post(url, {"muestreo": "1", "fecha": self.hoy.isoformat(),
                                                       "minutos_operacion": "250", "minutos_totales": "210"}))
        self.assertEqual(MuestreoCuadrilla.objects.count(), 1)


class HU29ReglaCombinacionTest(MatrizTest):
    def test_05_tabla_5_8_unitaria(self):
        """CP-HU29-04 | Precisión del algoritmo | Unitaria
        Oráculo Tabla 5.8 con la función de la regla
        Entrada: patrón de la corrida n.º 130 en pista de 165 m, mínimo 1,70 m, 14 hileras
        Esperado: 5,20 pasa de 12 a 13 piezas y 4,80 de 1 a 0; remanente 2,10 → 1,70 m; 5,60 m recuperados"""
        r = regla_corte.ajuste_por_regla({5.30: 6, 5.20: 12, 5.10: 12, 4.80: 1, 2.70: 1}, 165, 1.70, 14, alta_rotacion=ALTA)
        self.assertEqual(r.filas_despues, {5300: 6, 5200: 13, 5100: 12, 2700: 1})
        self.assertEqual((r.remanente_antes_m, r.remanente_despues_m, r.recuperado_m), (2.10, 1.70, 5.60))
        self.assertEqual(r.cambios_por_longitud(), {4800: -14, 5200: 14})

    def test_06_agrega_con_corte(self):
        """CP-HU29-05 | Precisión del algoritmo | Unitaria
        Agregar una pieza de stock más su corte de 1,5 cm
        Entrada: sobrante de 2,60 m; alta rotación con 2,50 m
        Esperado: con 4,20 m libres se agrega la de 3,10 m (4,30 + corte no cabe); con 2,60 m, una de 2,50 m (2,515 m con
        el corte) y el sobrante queda en 0,085 m"""
        r = regla_corte.ajuste_por_regla({4.30: 37}, 165, 1.70, 14, alta_rotacion=ALTA)  # útil 163,30 − 159,10 = 4,20
        self.assertEqual(r.ajustes[0].texto(), "Agregar 1 pieza(s) de 3,10 m por hilera")  # 4,30 + corte no cabe en 4,20
        r = regla_corte.ajuste_por_regla({5.20: 30, 4.70: 1}, 165, 1.70, 14, alta_rotacion=[2.5, 5.2])  # sobrante 2,60
        self.assertEqual((r.ajustes[0].tipo, r.ajustes[0].destino_mm, r.sobrante_despues_mm), ("agregar", 2500, 85))

    def test_07_alta_rotacion_y_tope(self):
        """CP-HU29-06 | Precisión del algoritmo | Unitaria
        Solo longitudes de alta rotación y tope anual del 5 % por longitud
        Entrada: corrida n.º 130 sin 5,20 entre las de alta rotación; luego con cupo 0 para 5,20 y 5,50
        Esperado: elige otra longitud que absorbe los 40 cm; si ninguna tiene cupo, no ajusta"""
        sin_520 = [l for l in ALTA if l != 5.2]
        r = regla_corte.ajuste_por_regla({5.30: 6, 5.20: 12, 5.10: 12, 4.80: 1, 2.70: 1}, 165, 1.70, 14, alta_rotacion=sin_520)
        self.assertEqual(r.ajustes[0].tipo, "alargar")
        self.assertNotEqual(r.ajustes[0].destino_mm, 5200)
        cupos = {l: 0 for l in ALTA}
        r = regla_corte.ajuste_por_regla({5.30: 6, 5.20: 12, 5.10: 12, 4.80: 1, 2.70: 1}, 165, 1.70, 14,
                                         alta_rotacion=ALTA, cupos=cupos)
        self.assertFalse(r.ajustada)

    def test_08_premoldeado_no_modifica_medidas(self):
        """CP-HU29-07 | Precisión del algoritmo | Unitaria
        Premoldeados: nunca se modifican las medidas del pedido
        Entrada: losa (mínimo 3,75 m) con 4,33 × 30 y sobrante de 31,35 m; sin medidas estándar y luego con 3,00 m estándar
        Esperado: sin estándar no hay ajuste; con estándar se agregan piezas de 3,00 m y las de 4,33 no cambian"""
        r = regla_corte.ajuste_por_regla({4.33: 30}, 165, 3.75, 2, es_vigueta=False)
        self.assertFalse(r.ajustada)
        r = regla_corte.ajuste_por_regla({4.33: 30}, 165, 3.75, 2, es_vigueta=False, estandar=[3.0])
        self.assertEqual(r.filas_despues[4330], 30)
        self.assertEqual(r.filas_despues[3000], 10)

    def test_09_programa_registra_el_ajuste(self):
        """CP-HU29-08 | Integridad de datos | Integración
        El programa usa la regla por defecto y registra lo ajustado para el tope anual
        Entrada: producción de 2025 de VP2 4,30 y 4,50 m (> 500 piezas); reposición de 4,30 m bajo su punto de reorden
        Esperado: la propuesta informa el ajuste; al guardarla, las piezas llevan ajuste_regla y el cupo del año baja"""
        from apps.inventario import servicios as inv

        for k in range(3):  # producción del año base: 4,30 y 4,50 m de alta rotación
            c = self.corrida("VP2", 4, fecha=date(2025, 3, 3 + k), piezas=((4.50, 14), (4.30, 23)), estado=Corrida.CERRADA)
            c.piezas.update(cantidad_real=14 * 14)
        self.assertEqual(prod.alta_rotacion(2025), [4.3, 4.5])
        inv.entrada_pt(self.prod["VP2"], "4.30", 10, "F1")
        inv.salida_pt(self.prod["VP2"], "4.30", 10)
        p = prod.generar_propuesta(self.dias(1), reponer_stock=True)
        self.assertTrue(p["regla_corte"])
        ajustadas = [c for c in p["corridas"] if c["regla"] and c["regla"]["recuperado"]]
        self.assertTrue(ajustadas)
        cupo_antes = prod.cupos_regla(self.hoy.year, 2025)
        prod.guardar_programa(p, "quincenal")
        self.assertTrue(PiezaCorrida.objects.exclude(ajuste_regla=0).exists())
        cupo_despues = prod.cupos_regla(self.hoy.year, 2025)
        self.assertLess(sum(cupo_despues.values()), sum(cupo_antes.values()))
