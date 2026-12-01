"""Matriz de pruebas — Procedimiento de seguimiento de pedidos del Capítulo V (apartado 5.2.1.5).

Ciclo de estados (Cuadro 5.3), regla de la fecha comprometida (casos 1 a 4), reserva,
cambios de fecha con motivo y alertas de riesgo (HU-02, HU-04, HU-18 y HU-24).
"""
from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from apps.catalogo.calendario import habil_siguiente, sumar_habiles
from apps.catalogo.models import Parametro
from apps.inventario import servicios as inv
from apps.inventario.models import OrdenCompra
from apps.catalogo.models import Proveedor
from apps.pedidos import servicios as ped
from apps.pedidos.models import CambioFecha, Cliente, LineaPedido, Pedido
from apps.produccion import servicios as prod
from apps.produccion.models import Corrida, Ensayo, PiezaCorrida

from .matriz import MatrizTest


class SeguimientoBase(MatrizTest):
    def nuevo_pedido(self, codigo, lineas, solicitada=None, comprometer=True):
        cli, _ = Cliente.objects.get_or_create(codigo="CLI-0524")
        p = Pedido.objects.create(codigo=codigo, cliente=cli, fecha_solicitada=solicitada or self.dias(15))
        for producto, longitud, cantidad in lineas:
            LineaPedido.objects.create(pedido=p, producto=self.prod[producto], longitud_m=Decimal(str(longitud)),
                                       cantidad=cantidad)
        if comprometer:
            ped.comprometer(p)
            p.refresh_from_db()
        return p

    def asignar(self, pedido, corrida):
        for l in pedido.lineas.all():
            PiezaCorrida.objects.create(corrida=corrida, longitud_m=l.longitud_m, cantidad_plan=l.cantidad,
                                        piezas_por_hilera=-(-l.cantidad // corrida.hileras), linea_pedido=l)
        pedido.actualizar_estado()
        pedido.refresh_from_db()


class HU02ReglaFechaComprometidaTest(SeguimientoBase):
    def test_06_regla1_vigueta_con_existencia(self):
        """CP-HU02-06 | Precisión del algoritmo | Caja negra
        Regla 1: vigueta con existencia de todas sus longitudes
        Entrada: 140 piezas de VP2 4,30 m y 70 de VP1 3,00 m en el patio; pedido de 100 y 50
        Esperado: fecha = día hábil siguiente; el pedido pasa de Confirmado a Reservado sin programarse"""
        inv.entrada_pt(self.prod["VP2"], "4.30", 140, "F1")
        inv.entrada_pt(self.prod["VP1"], "3.00", 70, "F3")
        self.entrar("comercial")
        r = self.client.post(reverse("pedidos:crear"), self.datos_pedido(
            "SO905001", lineas=(("VP2", "4.30", "100"), ("VP1", "3.00", "50"))))
        self.assertEqual(r.status_code, 302)
        p = Pedido.objects.get(codigo="SO905001")
        self.assertEqual(p.fecha_comprometida, habil_siguiente(self.hoy))
        self.assertEqual(p.estado, Pedido.RESERVADO)
        self.assertEqual(list(p.historial.values_list("estado", flat=True)), [Pedido.CONFIRMADO, Pedido.RESERVADO])
        self.assertIn("F1", p.ubicacion_reserva)

    def test_07_regla2_corrida_programada(self):
        """CP-HU02-07 | Precisión del algoritmo | Unitaria
        Regla 2: vigueta sin existencia de una longitud, con corrida programada del mismo tipo
        Entrada: VP2 4,30 m con stock y 4,50 m sin stock; corrida de VP2 programada a 3 días
        Esperado: fecha = día hábil siguiente al corte (vaciado + 1 día hábil de corte + 1)"""
        inv.entrada_pt(self.prod["VP2"], "4.30", 140, "F1")
        vaciado = sumar_habiles(self.dias(3), 0)
        self.corrida("VP2", 4, fecha=vaciado)
        r = ped.promesa_entrega([
            {"producto": self.prod["VP2"], "longitud": Decimal("4.30"), "cantidad": 50},
            {"producto": self.prod["VP2"], "longitud": Decimal("4.50"), "cantidad": 28}], self.hoy)
        self.assertEqual(r["fecha"], habil_siguiente(sumar_habiles(vaciado, 1)))
        self.assertEqual(r["regla"], [1, 2])
        self.assertEqual((r["stock"][0], r["stock"][1]), (True, False))

    def test_08_regla2_sin_corrida_programada(self):
        """CP-HU02-08 | Precisión del algoritmo | Unitaria
        Regla 2 sin corrida programada del tipo
        Entrada: VP3 de 4,90 m sin existencia ni corrida; pistas de vigueta libres
        Esperado: primera ventana de la viguetera (mañana hábil) + corte + 1 día hábil"""
        r = ped.promesa_entrega([{"producto": self.prod["VP3"], "longitud": Decimal("4.90"), "cantidad": 28}], self.hoy)
        self.assertEqual(r["fecha"], sumar_habiles(self.manana_habil(), 2))

    def test_09_regla3_premoldeado_y_margen_editable(self):
        """CP-HU02-09 | Precisión del algoritmo | Unitaria
        Regla 3: premoldeado con pista y extrusora libres y materia prima cubierta
        Entrada: LH 16/60 4,33 m × 40; luego el margen editado de 2 a 0 días hábiles
        Esperado: vaciado + 1 + 2 días hábiles; con margen 0, vaciado + 1"""
        self.stock_mp()
        lineas = [{"producto": self.prod["LH 16/60"], "longitud": Decimal("4.33"), "cantidad": 40}]
        self.assertEqual(ped.promesa_entrega(lineas, self.hoy)["fecha"], sumar_habiles(self.manana_habil(), 3))
        Parametro.objects.filter(clave="margen-premoldeado-d").update(valor=0)
        self.assertEqual(ped.promesa_entrega(lineas, self.hoy)["fecha"], sumar_habiles(self.manana_habil(), 1))

    def test_10_regla3_materia_prima_no_cubierta(self):
        """CP-HU02-10 | Precisión del algoritmo | Integración
        Regla 3 con la materia prima no cubierta
        Entrada: sin cemento en almacén; orden de compra pendiente con entrega esperada a 5 días
        Esperado: el vaciado se corre a la entrega esperada; fecha = entrega + 3 días hábiles"""
        self.stock_mp({"ACE": 10000, "ARE": 100, "GRA": 100, "ADI": 100})
        llegada = sumar_habiles(self.dias(5), 0)
        OrdenCompra.objects.create(codigo="OC-T-1", insumo=self.ins["CEM"], proveedor=Proveedor.objects.first(),
                                   cantidad=Decimal("30000"), fecha_pedido=self.hoy, fecha_esperada=llegada)
        r = ped.promesa_entrega([{"producto": self.prod["LH 16/60"], "longitud": Decimal("4.33"), "cantidad": 40}],
                                self.hoy)
        self.assertEqual(r["fecha"], sumar_habiles(llegada, 3))
        self.assertTrue(any("Cemento" in n for n in r["notas"]))

    def test_11_regla4_aviso_al_cliente(self):
        """CP-HU02-11 | Comportamiento de la interfaz | Caja negra
        Regla 4: la fecha calculada supera la solicitada
        Entrada: losa de 1 corrida solicitada para mañana
        Esperado: la pantalla avisa «Informe la fecha al cliente antes de aceptar»"""
        self.stock_mp()
        self.entrar("comercial")
        r = self.client.post(reverse("pedidos:crear"), self.datos_pedido(solicitada=self.dias(1), guardar=False))
        self.assertContains(r, "Informe la fecha al cliente antes de aceptar")
        r = self.client.post(reverse("pedidos:crear"), self.datos_pedido(solicitada=self.dias(30), guardar=False))
        self.assertNotContains(r, "Informe la fecha al cliente antes de aceptar")

    def test_12_dias_habiles(self):
        """CP-HU02-12 | Precisión del algoritmo | Unitaria
        La fecha se cuenta en días hábiles (lunes a sábado, 313 al año)
        Entrada: confirmación un sábado; vigueta con existencia
        Esperado: se compromete el lunes siguiente, no el domingo"""
        inv.entrada_pt(self.prod["VP2"], "4.30", 140, "F1")
        sabado = self.hoy + timedelta(days=(5 - self.hoy.weekday()) % 7)
        r = ped.promesa_entrega([{"producto": self.prod["VP2"], "longitud": Decimal("4.30"), "cantidad": 10}], sabado)
        self.assertEqual(r["fecha"], sabado + timedelta(days=2))
        self.assertEqual(r["fecha"].weekday(), 0)


class HU04CicloEstadosTest(SeguimientoBase):
    def test_06_premoldeado_seis_estados(self):
        """CP-HU04-06 | Integridad de datos | Integración
        Un premoldeado recorre los seis estados del Cuadro 5.3
        Entrada: LH 16/60 4,33 m × 20; corrida asignada, iniciada, cerrada con ensayo conforme, reservada y despachada
        Esperado: Confirmado → Programado → En producción → En patio → Reservado → Despachado, con responsable"""
        self.stock_mp()
        p = self.nuevo_pedido("SO905101", [("LH 16/60", "4.33", 20)])
        c = self.corrida("LH 16/60", 1, piezas=())
        self.asignar(p, c)
        prod.iniciar_corrida(c)
        prod.cerrar_corrida(c, {}, Decimal("121.7"), resistencia_transferencia="24")
        ped.reservar(p, ubicacion="F2")
        ped.registrar_despacho(p, {l.pk: l.cantidad for l in p.lineas.all()})
        p.refresh_from_db()
        historial = list(p.historial.all())
        self.assertEqual([h.estado for h in historial], [e for e, _ in Pedido.ESTADOS])
        self.assertEqual(historial[4].responsable, "Área comercial")
        self.assertEqual(historial[3].responsable, "Encargado de pista y laboratorio")

    def test_07_en_patio_exige_ensayo_conforme(self):
        """CP-HU04-07 | Integridad de datos | Integración
        En patio exige el ensayo de transferencia conforme
        Entrada: corrida cerrada sin ensayo; luego ensayo de 24 h de 25 MPa registrado por laboratorio
        Esperado: sigue En producción hasta el ensayo; con el ensayo conforme pasa a En patio"""
        self.stock_mp()
        p = self.nuevo_pedido("SO905102", [("LH 16/60", "4.33", 20)])
        c = self.corrida("LH 16/60", 1, piezas=())
        self.asignar(p, c)
        prod.iniciar_corrida(c)
        prod.cerrar_corrida(c, {}, Decimal("121.7"))
        p.refresh_from_db()
        self.assertEqual(p.estado, Pedido.EN_PRODUCCION)
        self.entrar("laboratorio")
        self.client.post(reverse("produccion:corrida", args=[c.pk]),
                         {"accion": "ensayo", "edad": "24h", "fecha": self.hoy.isoformat(), "resistencia_mpa": "25"})
        p.refresh_from_db()
        self.assertEqual(p.estado, Pedido.EN_PATIO)

    def test_08_ensayo_no_conforme_impide_cortar(self):
        """CP-HU04-08 | Validación de entrada | Integración
        Ensayo de transferencia bajo el mínimo para destensar
        Entrada: cierre con 15 MPa (mínimo de la vigueta 21 MPa)
        Esperado: se rechaza el corte; la corrida no se cierra ni descuenta materia prima"""
        self.stock_mp()
        c = self.corrida("VP2", 4)
        with self.assertRaisesMessage(ValueError, "no alcanza"):
            prod.cerrar_corrida(c, {}, "59.4", resistencia_transferencia="15")
        c.refresh_from_db()
        self.assertNotEqual(c.estado, Corrida.CERRADA)
        self.assertFalse(c.consumos.exists())

    def test_09_reserva_sin_piezas(self):
        """CP-HU04-09 | Validación de entrada | Integración
        Reservar sin piezas libres en el patio
        Entrada: pedido En patio cuyas piezas fueron apartadas por otro pedido de stock
        Esperado: la reserva se rechaza con un mensaje que indica las piezas libres"""
        self.stock_mp()
        p = self.nuevo_pedido("SO905103", [("VP2", "4.50", 168)])
        c = self.corrida("VP2", 4, piezas=())
        self.asignar(p, c)  # 12 piezas de 4,50 m por hilera = 54 m; remanente 111 m
        prod.iniciar_corrida(c)
        prod.cerrar_corrida(c, {}, "111", resistencia_transferencia="25")
        p.refresh_from_db()
        self.assertEqual(p.estado, Pedido.EN_PATIO)
        inv.salida_pt(self.prod["VP2"], Decimal("4.50"), 100)  # p. ej. un ajuste por conteo físico
        with self.assertRaisesMessage(ValueError, "piezas libres"):
            ped.reservar(p)

    def test_10_solo_reservado_se_despacha(self):
        """CP-HU18-09 | Integridad de datos | Caja negra
        Solo un pedido Reservado puede despacharse
        Entrada: pedido En patio (sin reserva) y el mismo pedido ya Reservado
        Esperado: el despacho se rechaza En patio y se acepta Reservado"""
        self.stock_mp()
        p = self.nuevo_pedido("SO905104", [("LH 16/60", "4.33", 20)])
        c = self.corrida("LH 16/60", 1, piezas=())
        self.asignar(p, c)
        prod.iniciar_corrida(c)
        prod.cerrar_corrida(c, {}, Decimal("121.7"), resistencia_transferencia="24")
        linea = p.lineas.get()
        with self.assertRaisesMessage(ValueError, "Solo se despacha un pedido Reservado"):
            ped.registrar_despacho(p, {linea.pk: 20})
        self.entrar("despacho")
        r = self.client.get(reverse("pedidos:despachar", args=[p.pk]))
        self.assertRedirects(r, reverse("pedidos:detalle", args=[p.pk]))
        ped.reservar(p)
        ped.registrar_despacho(p, {linea.pk: 20})
        p.refresh_from_db()
        self.assertEqual(p.estado, Pedido.DESPACHADO)

    def test_11_migracion_producido(self):
        """CP-HU04-10 | Integridad de datos | Unitaria
        Migración del estado «Producido»
        Entrada: un pedido guardado con el estado anterior «producido»
        Esperado: la migración lo deja «En patio»"""
        import importlib

        from django.apps import apps as registro

        p = self.nuevo_pedido("SO905105", [("LH 16/60", "4.33", 20)], comprometer=False)
        Pedido.objects.filter(pk=p.pk).update(estado="producido")
        migracion = importlib.import_module("apps.pedidos.migrations.0002_pedido_reservado_en_pedido_reservado_por_and_more")
        migracion.producido_a_en_patio(registro, None)
        p.refresh_from_db()
        self.assertEqual(p.estado, Pedido.EN_PATIO)


class HU24CambiosYAlertasTest(SeguimientoBase):
    def setUp(self):
        self.stock_mp()
        self.p = self.nuevo_pedido("SO905201", [("LH 16/60", "4.33", 20)])

    def test_01_cambio_sin_motivo(self):
        """CP-HU24-01 | Validación de entrada | Caja negra
        Cambio de fecha comprometida sin motivo
        Entrada: nueva fecha a 10 días y motivo vacío
        Esperado: «Indique el motivo»; la fecha no cambia y no se registra nada"""
        anterior = self.p.fecha_comprometida
        self.entrar("comercial")
        r = self.client.post(reverse("pedidos:detalle", args=[self.p.pk]),
                             {"cambiar_fecha": "1", "fecha_nueva": self.dias(10).isoformat(), "motivo": ""})
        self.assertContains(r, "Indique el motivo")
        self.p.refresh_from_db()
        self.assertEqual(self.p.fecha_comprometida, anterior)
        self.assertFalse(CambioFecha.objects.exists())
        with self.assertRaises(ValueError):
            ped.cambiar_fecha(self.p, self.dias(10), "", "")

    def test_02_otro_sin_detalle(self):
        """CP-HU24-02 | Validación de entrada | Unitaria
        Motivo «Otro» sin descripción y motivo fuera de la lista
        Entrada: motivo='otro' con detalle vacío; motivo='lluvia'
        Esperado: ambos se rechazan"""
        with self.assertRaisesMessage(ValueError, "describir"):
            ped.cambiar_fecha(self.p, self.dias(10), CambioFecha.OTRO, "  ")
        with self.assertRaisesMessage(ValueError, "lista cerrada"):
            ped.cambiar_fecha(self.p, self.dias(10), "lluvia", "")

    def test_03_cambio_valido(self):
        """CP-HU24-03 | Integridad de datos | Caja negra
        Cambio de fecha con motivo de la lista
        Entrada: nueva fecha a 12 días, motivo «Materia prima no cubierta»
        Esperado: se guarda fecha anterior, nueva, motivo, usuario y fecha-hora; el pedido toma la nueva fecha"""
        anterior = self.p.fecha_comprometida
        self.entrar("comercial")
        r = self.client.post(reverse("pedidos:detalle", args=[self.p.pk]),
                             {"cambiar_fecha": "1", "fecha_nueva": self.dias(12).isoformat(), "motivo": "mp",
                              "detalle": "Cemento llega el jueves"})
        self.assertEqual(r.status_code, 302)
        cambio = CambioFecha.objects.get()
        self.assertEqual((cambio.fecha_anterior, cambio.fecha_nueva, cambio.usuario.username),
                         (anterior, self.dias(12), "comercial"))
        self.assertIsNotNone(cambio.registrado_en)
        self.p.refresh_from_db()
        self.assertEqual(self.p.fecha_comprometida, self.dias(12))

    def test_04_alerta_materia_prima(self):
        """CP-HU24-04 | Precisión del algoritmo | Integración
        Alerta: el requerimiento de materiales de la corrida no está cubierto
        Entrada: corrida programada del pedido que consume más cemento del que hay y sin órdenes pendientes
        Esperado: alerta de tipo «mp» para el área comercial"""
        c = self.corrida("LH 16/60", 1, fecha=self.dias(2), piezas=())
        self.asignar(self.p, c)
        inv.ajustar_por_conteo(self.ins["CEM"], 100)
        tipos = {a["tipo"] for a in ped.alertas_pedidos()}
        self.assertIn(ped.ALERTA_MP, tipos)

    def test_05_alerta_corrida_no_iniciada(self):
        """CP-HU24-05 | Precisión del algoritmo | Integración
        Alerta: la corrida no se inició en la fecha prevista
        Entrada: corrida del pedido programada para ayer y aún «Programada»
        Esperado: alerta de tipo «corrida»; la página de alertas la muestra al área comercial"""
        c = self.corrida("LH 16/60", 1, fecha=self.dias(-1), piezas=())
        self.asignar(self.p, c)
        self.assertIn(ped.ALERTA_CORRIDA, {a["tipo"] for a in ped.alertas_pedidos()})
        self.entrar("comercial")
        self.assertContains(self.client.get(reverse("pedidos:alertas")), "no se inició")

    def test_06_alerta_ensayo(self):
        """CP-HU24-06 | Precisión del algoritmo | Integración
        Alerta: el ensayo de transferencia no alcanza la resistencia para destensar
        Entrada: corrida del pedido en proceso con ensayo de 24 h de 12 MPa
        Esperado: alerta de tipo «ensayo»"""
        c = self.corrida("LH 16/60", 1, piezas=())
        self.asignar(self.p, c)
        prod.iniciar_corrida(c)
        Ensayo.objects.create(corrida=c, edad="24h", fecha=self.hoy, resistencia_mpa=Decimal("12"))
        self.assertIn(ped.ALERTA_ENSAYO, {a["tipo"] for a in ped.alertas_pedidos()})

    def test_07_indicadores_tabla_5_13(self):
        """CP-HU24-07 | Precisión del algoritmo | Unitaria
        Indicadores de cumplimiento por familia (Tabla 5.13)
        Entrada: 2 pedidos de vigueta (1 a tiempo) y 1 de premoldeado a tiempo; 1 pedido sin fecha
        Esperado: vigueta 50 %, premoldeado 100 %, con fecha comprometida 75 %"""
        cli = Cliente.objects.create(codigo="CLI-0713")
        inv.entrada_pt(self.prod["VP1"], "3.00", 28, "F1")
        inv.entrada_pt(self.prod["LH 16/60"], "4.33", 20, "F1")
        Pedido.objects.exclude(pk__in=[]).delete()
        for codigo, prod_, lon, entrega in (("SO905301", "VP1", "3.00", -5), ("SO905302", "VP1", "3.00", -2),
                                            ("SO905303", "LH 16/60", "4.33", -5)):
            p = Pedido.objects.create(codigo=codigo, cliente=cli, fecha_confirmacion=self.dias(-10),
                                      fecha_solicitada=self.dias(-5), fecha_comprometida=self.dias(-5))
            l = LineaPedido.objects.create(pedido=p, producto=self.prod[prod_], longitud_m=Decimal(lon),
                                           cantidad=14 if prod_ == "VP1" else 20, atender_de_stock=True)
            self.reservado(p)
            ped.registrar_despacho(p, {l.pk: l.cantidad}, fecha=self.dias(entrega))
        Pedido.objects.create(codigo="SO905304", cliente=cli, fecha_solicitada=self.dias(5))
        ind = ped.indicadores_pedidos()
        self.assertEqual((ind["vigueta_en_plazo"], ind["premoldeado_en_fecha"], ind["con_fecha"]), (50.0, 100.0, 75.0))
