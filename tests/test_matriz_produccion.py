"""Matriz de pruebas — Producción (HU-05 a HU-07, HU-10 a HU-12, HU-16 y HU-17)."""
from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from apps.inventario import servicios as inv
from apps.inventario.models import MovimientoInventario
from apps.pedidos.models import Cliente, LineaPedido, Pedido
from apps.produccion import servicios as prod
from apps.produccion.models import Corrida, Ensayo, EventoCambio, ProgramaProduccion

from .matriz import MatrizTest

P96 = "4,50 x 2\n4,33 x 26\n4,25 x 12\n4,01 x 13\n3,93 x 7\n3,46 x 2\n2,90 x 1"


class HU05ProgramaYCorteTest(MatrizTest):
    def pedido(self, codigo, lineas, comprometida):
        cli, _ = Cliente.objects.get_or_create(codigo="CLI-5")
        p = Pedido.objects.create(codigo=codigo, cliente=cli, fecha_solicitada=comprometida, fecha_comprometida=comprometida)
        for prod_, lon, n in lineas:
            LineaPedido.objects.create(pedido=p, producto=self.prod[prod_], longitud_m=Decimal(lon), cantidad=n)
        return p

    def test_01_programa_cubre_la_demanda(self):
        """CP-HU05-01 | Precisión del algoritmo | Integración
        El programa cubre exactamente cada línea de pedido
        Entrada: pedido P96 (LH 16/60, 63 piezas en 7 longitudes) y un pedido de LH 10/60
        Esperado: cada línea queda asignada con exactamente sus piezas"""
        p96 = self.pedido("SO905001", [("LH 16/60", "4.50", 2), ("LH 16/60", "4.33", 26), ("LH 16/60", "4.25", 12),
                                       ("LH 16/60", "4.01", 13), ("LH 16/60", "3.93", 7), ("LH 16/60", "3.46", 2),
                                       ("LH 16/60", "2.90", 1)], self.dias(5))
        otro = self.pedido("SO905002", [("LH 10/60", "3.80", 24)], self.dias(6))
        propuesta = prod.generar_propuesta(self.dias(1), reponer_stock=False, relleno=False)
        prod.guardar_programa(propuesta, "agrupado")
        for linea in list(p96.lineas.all()) + list(otro.lineas.all()):
            self.assertEqual(linea.piezas_programadas, linea.cantidad, str(linea))

    def test_02_sin_demanda(self):
        """CP-HU05-02 | Comportamiento de la interfaz | Caja negra
        Generar un programa sin pedidos pendientes
        Entrada: base sin pedidos; clic en «Calcular propuesta»
        Esperado: mensaje «No hay demanda pendiente de programar»"""
        self.entrar("gerencia")
        r = self.client.post(reverse("produccion:programas"), {"desde": self.dias(1).isoformat()}, follow=True)
        self.assertContains(r, "No hay demanda pendiente")

    def test_03_corte_formulario_valido(self):
        """CP-HU05-03 | Precisión del algoritmo | Caja negra
        Optimizador de corte con el pedido P96 real
        Entrada: LH 16/60, pista 1, demanda P96
        Esperado: 1 corrida; remanente 28,56 m por hilera; método Gilmore–Gomory"""
        self.entrar("gerencia")
        r = self.client.post(reverse("produccion:corte"), {"producto": self.prod["LH 16/60"].pk,
                                                          "pista": self.pistas[1].pk, "demanda": P96})
        self.assertEqual(r.context["r"].numero_corridas, 1)
        self.assertAlmostEqual(r.context["r"].corridas[0].remanente_por_hilera_m, 28.56, places=2)
        self.assertIn("Gilmore", r.context["r"].metodo)

    def test_04_corte_entradas_invalidas(self):
        """CP-HU05-04 | Validación de entrada | Caja negra
        Demanda de corte mal escrita
        Entrada: «4,33 por 26», «0 x 5», «4,33 x 0», «abc», vacío
        Esperado: cada caso muestra un mensaje de formato o de valor; ninguno produce error del servidor"""
        self.entrar("gerencia")
        for demanda in ("4,33 por 26", "0 x 5", "4,33 x 0", "abc", ""):
            with self.subTest(demanda=demanda):
                r = self.sin_error_servidor(self.client.post(reverse("produccion:corte"), {
                    "producto": self.prod["LH 16/60"].pk, "pista": self.pistas[1].pk, "demanda": demanda}))
                self.assertIsNone(r.context["r"])

    def test_05_corte_hileras_fuera_de_rango(self):
        """CP-HU05-05 | Validación de entrada | Caja negra
        Número de hileras fuera de rango
        Entrada: hileras = 0 y hileras = 21
        Esperado: el formulario rechaza ambos valores (rango 1–20)"""
        self.entrar("gerencia")
        for h in ("0", "21"):
            with self.subTest(hileras=h):
                r = self.client.post(reverse("produccion:corte"), {"producto": self.prod["VP1"].pk, "pista": self.pistas[4].pk,
                                                                  "hileras": h, "demanda": "3,00 x 14"})
                self.assertIsNone(r.context["r"])
                self.assertTrue(r.context["form"].errors.get("hileras"))

    def test_06_corte_pieza_mas_larga(self):
        """CP-HU05-06 | Validación de entrada | Caja negra
        Pieza más larga que la longitud útil de la hilera
        Entrada: LH 16/60 en pista de 165 m; pieza de 161,26 m (útil 165 − 3,75 = 161,25 m)
        Esperado: mensaje «no cabe en la longitud útil»"""
        self.entrar("gerencia")
        r = self.client.post(reverse("produccion:corte"), {"producto": self.prod["LH 16/60"].pk, "pista": self.pistas[1].pk,
                                                          "demanda": "161,26 x 2"}, follow=True)
        self.assertContains(r, "no cabe")

    def test_07_reposicion_de_stock(self):
        """CP-HU05-07 | Precisión del algoritmo | Integración
        Reposición automática de una longitud bajo su punto de reorden
        Entrada: VP2 4,30 m como única longitud vendida (todo el SS de 20.100 ml); 70 piezas; reposición activada
        Esperado: la propuesta incluye piezas de 4,30 m a stock hasta 2 × ROP − 70 o más"""
        inv.entrada_pt(self.prod["VP2"], "4.30", 140, "F1")
        inv.salida_pt(self.prod["VP2"], "4.30", 70)
        rop = [f for f in inv.resumen_pt() if f["longitud"] == Decimal("4.30")][0]["rop"]
        propuesta = prod.generar_propuesta(self.dias(1), reponer_stock=True, relleno=False)
        piezas = sum(f["cantidad"] for c in propuesta["corridas"] for f in c["filas"] if f["longitud"] == 4.3)
        self.assertGreaterEqual(piezas, 2 * rop - 70)

    def test_08_comercial_no_programa(self):
        """CP-HU05-08 | Validación de entrada | Caja negra
        Un rol sin permiso intenta generar el programa
        Entrada: usuario comercial hace POST a /produccion/programas/
        Esperado: 403 Acceso denegado; no se crea propuesta"""
        self.entrar("comercial")
        r = self.client.post(reverse("produccion:programas"), {"desde": self.dias(1).isoformat()})
        self.assertEqual(r.status_code, 403)


class HU06ReglasTest(MatrizTest):
    def test_01_propuesta_muestra_balance(self):
        """CP-HU06-01 | Comportamiento de la interfaz | Caja negra
        Comparación EDD frente a agrupamiento en pantalla
        Entrada: pedidos de LH 16/60 y LH 10/60 alternados; «Calcular propuesta»
        Esperado: la propuesta muestra ambas reglas, el balance (cambios evitados, horas, atraso) y el % de ocupación"""
        cli = Cliente.objects.create(codigo="CLI-6")
        for k, (lh, d) in enumerate([("LH 16/60", 3), ("LH 10/60", 4), ("LH 16/60", 5), ("LH 10/60", 6)]):
            p = Pedido.objects.create(codigo=f"SO90600{k}", cliente=cli, fecha_solicitada=self.dias(d), fecha_comprometida=self.dias(d))
            LineaPedido.objects.create(pedido=p, producto=self.prod[lh], longitud_m=Decimal("4.00"), cantidad=74)
        self.entrar("gerencia")
        r = self.client.post(reverse("produccion:programas"), {"desde": self.dias(1).isoformat()}, follow=True)
        for texto in ("Secuencia EDD", "Secuencia con agrupamiento", "Cambios evitados", "Atraso adicional", "Ocupación"):
            self.assertContains(r, texto)


class HU07AprobarTest(MatrizTest):
    def setUp(self):
        self.programa = ProgramaProduccion.objects.create(nombre="Semana 1", fecha_inicio=self.dias(1))
        c = self.corrida("VP1", 5, fecha=self.dias(1), piezas=((3.0, 50),))
        c.programa = self.programa
        c.save()

    def test_01_aprobar(self):
        """CP-HU07-01 | Integridad de datos | Caja negra
        Aprobación del programa por Gerencia
        Entrada: programa en borrador; clic en «Aprobar programa»
        Esperado: estado Aprobado, con usuario y fecha de aprobación"""
        self.entrar("gerencia")
        self.client.post(reverse("produccion:programa", args=[self.programa.pk]), {"aprobar": "1"})
        self.programa.refresh_from_db()
        self.assertEqual(self.programa.estado, ProgramaProduccion.APROBADO)
        self.assertEqual(self.programa.aprobado_por.username, "gerencia")
        self.assertIsNotNone(self.programa.aprobado_en)

    def test_02_pista_no_aprueba(self):
        """CP-HU07-02 | Validación de entrada | Caja negra
        Un encargado de pista intenta aprobar
        Entrada: usuario pista envía «aprobar»
        Esperado: el programa sigue en borrador"""
        self.entrar("pista")
        self.client.post(reverse("produccion:programa", args=[self.programa.pk]), {"aprobar": "1"})
        self.programa.refresh_from_db()
        self.assertEqual(self.programa.estado, ProgramaProduccion.BORRADOR)

    def test_03_aviso_borrador(self):
        """CP-HU07-03 | Comportamiento de la interfaz | Caja negra
        Aviso de programa no aprobado en el programa del día
        Entrada: encargado de pista abre el programa de mañana
        Esperado: aviso «Programa en borrador: pendiente de aprobación»"""
        self.entrar("pista")
        r = self.client.get(reverse("produccion:programa_dia"), {"fecha": self.dias(1).isoformat()})
        self.assertContains(r, "pendiente de aprobación")


class HU10CierreCorridaTest(MatrizTest):
    def setUp(self):
        self.stock_mp()
        # VP2, 14 hileras: 12 × 4,50 + 12 × 4,30 = 105,6 m por hilera → remanente 59,4 m
        self.c = self.corrida("VP2", 4)
        self.entrar("laboratorio")

    def cerrar(self, remanente="59.4", cantidades=None, observado="0"):
        datos = {"remanente_por_hilera": remanente, "ml_observados": observado, "ubicacion": "F2"}
        for p in self.c.piezas.all():
            datos[f"p_{p.pk}"] = (cantidades or {}).get(float(p.longitud_m), p.cantidad_plan)
        return self.sin_error_servidor(self.client.post(reverse("produccion:cerrar", args=[self.c.pk]), datos))

    def assertNoCerrada(self):
        self.c.refresh_from_db()
        self.assertNotEqual(self.c.estado, Corrida.CERRADA)
        self.assertFalse(MovimientoInventario.objects.filter(corrida=self.c).exists())
        self.assertEqual(inv.saldo_pt(self.prod["VP2"], "4.50"), 0)

    def test_01_cierre_valido(self):
        """CP-HU10-01 | Integridad de datos | Caja negra
        Cierre de corrida con datos válidos
        Entrada: 168 + 168 piezas, remanente 59,4 m por hilera, ubicación F2
        Esperado: corrida cerrada, consumo por lote, 168 piezas de cada longitud en F2"""
        self.assertEqual(self.cerrar().status_code, 302)
        self.c.refresh_from_db()
        self.assertEqual(self.c.estado, Corrida.CERRADA)
        self.assertEqual(inv.saldo_pt(self.prod["VP2"], "4.50"), 168)

    def test_02_remanente_negativo(self):
        """CP-HU10-02 | Validación de entrada | Caja negra
        Remanente negativo
        Entrada: remanente = −1
        Esperado: error del formulario; nada se guarda"""
        self.cerrar(remanente="-1")
        self.assertNoCerrada()

    def test_03_cantidad_negativa(self):
        """CP-HU10-03 | Validación de entrada | Caja negra
        Cantidad cortada negativa
        Entrada: −5 piezas de 4,50 m
        Esperado: mensaje en español; no se descuenta materia prima ni entra producto"""
        r = self.cerrar(cantidades={4.5: "-5"})
        self.assertContains(r, "negativ")
        self.assertNoCerrada()

    def test_04_cantidad_texto(self):
        """CP-HU10-04 | Validación de entrada | Caja negra
        Cantidad cortada con texto
        Entrada: 'ciento sesenta' en piezas de 4,50 m
        Esperado: mensaje claro en español (no un error técnico en inglés); nada se guarda"""
        r = self.cerrar(cantidades={4.5: "ciento sesenta"})
        self.assertNotContains(r, "invalid literal")
        self.assertNoCerrada()

    def test_05_excede_longitud_de_pista(self):
        """CP-HU10-05 | Validación de entrada | Caja negra
        Piezas + remanente mayores que la longitud de la pista
        Entrada: piezas que ocupan 105,6 m por hilera y remanente 70 m (total 175,6 m en una pista de 165 m)
        Esperado: se rechaza por inconsistente (la pista no admite más de 165 m por hilera)"""
        r = self.cerrar(remanente="70")
        self.assertEqual(r.status_code, 200)
        self.assertNoCerrada()

    def test_08_tolerancia_por_hilera(self):
        """CP-HU10-08 | Validación de entrada | Caja negra
        Tolerancia de 0,01 m por hilera en el cierre
        Entrada: 105,6 m de piezas + remanente 59,42 m (excede 0,02 m) y luego 59,41 m (excede 0,01 m)
        Esperado: el primero se rechaza; el segundo se acepta"""
        with self.assertRaises(ValueError):
            prod.cerrar_corrida(self.c, {}, "59.42")
        prod.cerrar_corrida(self.c, {}, "59.41")
        self.c.refresh_from_db()
        self.assertEqual(self.c.estado, Corrida.CERRADA)

    def test_06_cierre_doble(self):
        """CP-HU10-06 | Integridad de datos | Integración
        Intento de cerrar dos veces la misma corrida
        Entrada: cierre válido y luego un segundo cierre
        Esperado: el segundo se rechaza; el consumo y el producto no se duplican"""
        self.cerrar()
        consumos = MovimientoInventario.objects.filter(corrida=self.c).count()
        r = self.client.get(reverse("produccion:cerrar", args=[self.c.pk]), follow=True)
        self.assertContains(r, "ya está cerrada")
        with self.assertRaises(ValueError):
            prod.cerrar_corrida(Corrida.objects.get(pk=self.c.pk), {}, Decimal("59.4"))
        self.assertEqual(MovimientoInventario.objects.filter(corrida=self.c).count(), consumos)
        self.assertEqual(inv.saldo_pt(self.prod["VP2"], "4.50"), 168)

    def test_07_remanente_evitable(self):
        """CP-HU10-07 | Precisión del algoritmo | Unitaria
        Cálculo del remanente evitable
        Entrada: mínimo técnico VP = 1,70 m (Tabla 4.3); remanentes 1,50 / 1,70 / 2,10 m por hilera, 14 hileras
        Esperado: 0,00 / 0,00 / 5,60 m evitables (la corrida n.º 130 de la Tabla 5.8)"""
        for rem, esperado in (("1.50", "0"), ("1.70", "0"), ("2.10", "5.60")):
            with self.subTest(remanente=rem):
                self.c.remanente_por_hilera_m = Decimal(rem)
                self.c.remanente_total_m = Decimal(rem) * 14
                self.assertEqual(self.c.remanente_evitable_m, Decimal(esperado))


class HU11EnsayosTest(MatrizTest):
    def setUp(self):
        self.c = self.corrida("VP2", 4, fecha=self.dias(-2))
        self.entrar("laboratorio")

    def ensayo(self, edad="24h", fecha=None, mpa="24"):
        return self.sin_error_servidor(self.client.post(reverse("produccion:corrida", args=[self.c.pk]), {
            "accion": "ensayo", "edad": edad, "fecha": (fecha or self.dias(-1)).isoformat(), "resistencia_mpa": mpa}, follow=True))

    def test_01_ensayo_valido(self):
        """CP-HU11-01 | Integridad de datos | Caja negra
        Registro de un ensayo de 24 h
        Entrada: 24 MPa, fecha = día siguiente a la corrida
        Esperado: el ensayo queda ligado a la corrida y se informa «conforme»"""
        r = self.ensayo()
        self.assertContains(r, "conforme")
        self.assertEqual(self.c.ensayos.count(), 1)

    def test_02_resistencia_fuera_de_rango(self):
        """CP-HU11-02 | Validación de entrada | Caja negra
        Resistencia negativa, cero o absurda
        Entrada: −5 MPa, 0 MPa y 500 MPa
        Esperado: los tres se rechazan (rango físico 0 < MPa ≤ 100)"""
        for mpa in ("-5", "0", "500"):
            with self.subTest(mpa=mpa):
                self.ensayo(mpa=mpa)
                self.assertFalse(self.c.ensayos.exists())

    def test_03_fecha_anterior_a_la_corrida(self):
        """CP-HU11-03 | Validación de entrada | Caja negra
        Ensayo con fecha anterior al vaciado
        Entrada: corrida de hace 2 días; ensayo con fecha de hace 5 días
        Esperado: se rechaza; un ensayo no puede ser anterior a su corrida"""
        self.ensayo(fecha=self.dias(-5))
        self.assertFalse(self.c.ensayos.exists())

    def test_04_rol_sin_permiso(self):
        """CP-HU11-04 | Validación de entrada | Caja negra
        Un rol distinto de Laboratorio intenta registrar un ensayo
        Entrada: usuario pista envía un ensayo
        Esperado: no se registra"""
        self.client.logout()
        self.entrar("pista")
        self.client.post(reverse("produccion:corrida", args=[self.c.pk]), {
            "accion": "ensayo", "edad": "24h", "fecha": self.dias(-1).isoformat(), "resistencia_mpa": "24"})
        self.assertFalse(self.c.ensayos.exists())


class HU12NormaTest(MatrizTest):
    def test_01_limites_de_la_norma(self):
        """CP-HU12-01 | Precisión del algoritmo | Unitaria
        Límites de conformidad de la vigueta
        Entrada: 24 h con 20,99 / 21,00 MPa; 28 d con 30,99 / 31,00 MPa
        Esperado: no conforme / conforme en cada par"""
        c = self.corrida("VP2", 4, fecha=self.dias(-30))
        for edad, mpa, esperado in (("24h", "20.99", False), ("24h", "21.00", True), ("28d", "30.99", False), ("28d", "31.00", True)):
            with self.subTest(edad=edad, mpa=mpa):
                e = Ensayo(corrida=c, edad=edad, fecha=self.hoy, resistencia_mpa=Decimal(mpa))
                self.assertIs(e.conforme, esperado)

    def test_02_sin_norma(self):
        """CP-HU12-02 | Precisión del algoritmo | Unitaria
        Casos sin mínimo definido y ensayo de transferencia de premoldeados
        Entrada: vigueta a 7 días; losa hueca a 28 días; losa hueca a 24 h con 5 y 25 MPa (mínimo para destensar 21)
        Esperado: «—» sin evaluación (no un falso «no conforme»); a 24 h la losa se evalúa contra la resistencia de transferencia"""
        vp = self.corrida("VP2", 4)
        lh = self.corrida("LH 16/60", 1, piezas=((4.33, 10),))
        self.assertIsNone(Ensayo(corrida=vp, edad="7d", fecha=self.hoy, resistencia_mpa=Decimal("5")).conforme)
        self.assertIsNone(Ensayo(corrida=lh, edad="28d", fecha=self.hoy, resistencia_mpa=Decimal("5")).conforme)
        self.assertFalse(Ensayo(corrida=lh, edad="24h", fecha=self.hoy, resistencia_mpa=Decimal("5")).conforme)
        self.assertTrue(Ensayo(corrida=lh, edad="24h", fecha=self.hoy, resistencia_mpa=Decimal("25")).conforme)

    def test_03_marca_en_pantalla(self):
        """CP-HU12-03 | Comportamiento de la interfaz | Caja negra
        Marca visual de ensayos bajo el mínimo
        Entrada: un ensayo de 18 MPa a 24 h
        Esperado: la lista de ensayos muestra «Bajo el mínimo» y el porcentaje"""
        c = self.corrida("VP2", 4, fecha=self.dias(-2))
        Ensayo.objects.create(corrida=c, edad="24h", fecha=self.dias(-1), resistencia_mpa=Decimal("18"))
        self.entrar("laboratorio")
        r = self.client.get(reverse("produccion:ensayos"))
        self.assertContains(r, "Bajo el mínimo")
        self.assertContains(r, "1 de 1 ensayos")


class HU16ProgramaDiaTest(MatrizTest):
    def test_01_patron_visible(self):
        """CP-HU16-01 | Comportamiento de la interfaz | Caja negra
        Patrón de corte en el programa del día
        Entrada: corrida de VP2 hoy con 12 × 4,50 m y 12 × 4,30 m por hilera
        Esperado: se ven las longitudes, las piezas por hilera y el total (168)"""
        self.corrida("VP2", 4)
        self.entrar("pista")
        r = self.client.get(reverse("produccion:programa_dia"))
        for texto in ("4,50 m", "4,30 m", "168", "Iniciar vaciado"):
            self.assertContains(r, texto)

    def test_02_fecha_invalida_en_url(self):
        """CP-HU16-02 | Validación de entrada | Caja negra
        Fecha mal escrita en la dirección
        Entrada: /produccion/programa-del-dia/?fecha=mañana
        Esperado: muestra el programa de hoy, sin error del servidor"""
        self.entrar("pista")
        r = self.sin_error_servidor(self.client.get(reverse("produccion:programa_dia"), {"fecha": "mañana"}))
        self.assertEqual(r.context["fecha"], self.hoy)


class HU17VaciadoYCambiosTest(MatrizTest):
    def setUp(self):
        self.entrar("pista")

    def cambio(self, inicio, fin):
        f = "%Y-%m-%dT%H:%M"
        return self.sin_error_servidor(self.client.post(reverse("produccion:cambios"), {
            "cambio": "1", "pista": self.pistas[1].pk, "tipo_cambio": "v_e", "sentido": "viguetera → extrusora",
            "pista_limpia": "on", "molde_correcto": "on", "ganchos_colocados": "on",
            "inicio": inicio.strftime(f), "fin": fin.strftime(f), "observacion": ""}))

    def test_01_cambio_valido(self):
        """CP-HU17-01 | Precisión del algoritmo | Caja negra
        Cronometraje de un cambio de máquina
        Entrada: inicio 08:00, fin 09:30 de hoy
        Esperado: se registra con duración 1,5 h"""
        base = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
        self.cambio(base + timedelta(hours=8), base + timedelta(hours=9, minutes=30))
        self.assertEqual(EventoCambio.objects.get().duracion_h, 1.5)

    def test_02_fin_antes_del_inicio(self):
        """CP-HU17-02 | Validación de entrada | Caja negra
        Fin anterior o igual al inicio
        Entrada: inicio 10:00, fin 09:00
        Esperado: error «El fin debe ser posterior al inicio»"""
        base = timezone.localtime() - timedelta(days=1)
        r = self.cambio(base, base - timedelta(hours=1))
        self.assertContains(r, "posterior al inicio")
        self.assertFalse(EventoCambio.objects.exists())

    def test_03_fin_futuro(self):
        """CP-HU17-03 | Validación de entrada | Caja negra
        Cambio registrado en el futuro
        Entrada: fin = mañana
        Esperado: error «No se pueden registrar cambios en el futuro»"""
        ahora = timezone.localtime()
        r = self.cambio(ahora + timedelta(days=1), ahora + timedelta(days=1, hours=1))
        self.assertContains(r, "en el futuro")
        self.assertFalse(EventoCambio.objects.exists())

    def test_04_duracion_absurda(self):
        """CP-HU17-04 | Validación de entrada | Caja negra
        Duración imposible para un cambio
        Entrada: inicio hace 3 días y fin hoy (≈ 72 h)
        Esperado: se rechaza (máximo 24 h); evita distorsionar el tiempo estándar"""
        ahora = timezone.localtime() - timedelta(hours=1)
        self.cambio(ahora - timedelta(days=3), ahora)
        self.assertFalse(EventoCambio.objects.exists())

    def test_06_anio_mal_escrito(self):
        """CP-HU17-06 | Validación de entrada | Caja negra
        Año mal escrito en la pantalla de cambios
        Entrada: /produccion/cambios/?anio=veinticinco
        Esperado: muestra el año por defecto, sin error del servidor"""
        self.sin_error_servidor(self.client.get(reverse("produccion:cambios"), {"anio": "veinticinco"}))

    def test_05_iniciar_dos_veces(self):
        """CP-HU17-05 | Integridad de datos | Integración
        Iniciar el vaciado de una corrida ya iniciada
        Entrada: «Iniciar vaciado» dos veces
        Esperado: el segundo intento muestra «Solo se puede iniciar una corrida programada»"""
        c = self.corrida("VP1", 5, piezas=((3.0, 50),))
        self.client.post(reverse("produccion:corrida", args=[c.pk]), {"accion": "iniciar"})
        r = self.client.post(reverse("produccion:corrida", args=[c.pk]), {"accion": "iniciar"}, follow=True)
        self.assertContains(r, "Solo se puede iniciar")
