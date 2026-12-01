"""Matriz de pruebas — Seguimiento de pedidos (HU-01 a HU-04 y HU-18)."""
from datetime import timedelta
from decimal import Decimal

from django.urls import reverse

from apps.inventario import servicios as inv
from apps.pedidos import servicios as ped
from apps.pedidos.models import Cliente, LineaPedido, Pedido

from .matriz import MatrizTest


class HU01RegistrarPedidoTest(MatrizTest):
    def setUp(self):
        self.entrar("comercial")

    def test_01_pedido_valido(self):
        """CP-HU01-01 | Validación de entrada | Caja negra
        Registro de un pedido confirmado válido
        Entrada: SO900500, CLI-0100, LH 16/60 de 4,33 m × 20 piezas
        Esperado: se guarda, redirige al detalle y el cliente queda solo con su código"""
        r = self.enviar_pedido()
        self.assertEqual(r.status_code, 302)
        p = Pedido.objects.get(codigo="SO900500")
        self.assertEqual(p.cliente.codigo, "CLI-0100")
        self.assertIsNotNone(p.fecha_comprometida)

    def test_02_codigo_formato_invalido(self):
        """CP-HU01-02 | Validación de entrada | Caja negra
        Código SO con formato distinto al de Odoo
        Entrada: codigo=ABC123
        Esperado: el formulario muestra el error de formato y no se crea el pedido"""
        r = self.sin_error_servidor(self.enviar_pedido(codigo="ABC123"))
        self.assertContains(r, "formato de Odoo")
        self.assertFalse(Pedido.objects.exists())

    def test_03_codigo_duplicado(self):
        """CP-HU01-03 | Integridad de datos | Caja negra
        Código SO repetido
        Entrada: registrar dos veces SO900500
        Esperado: el segundo registro se rechaza; queda un solo pedido"""
        self.enviar_pedido()
        r = self.sin_error_servidor(self.enviar_pedido())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Pedido.objects.filter(codigo="SO900500").count(), 1)

    def test_04_codigo_minusculas(self):
        """CP-HU01-04 | Validación de entrada | Caja negra
        Código SO escrito en minúsculas y con espacios
        Entrada: codigo=' so900501 '
        Esperado: se normaliza a SO900501 y se acepta"""
        r = self.enviar_pedido(codigo=" so900501 ")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Pedido.objects.filter(codigo="SO900501").exists())

    def test_05_longitud_fuera_de_rango(self):
        """CP-HU01-05 | Validación de entrada | Caja negra
        Longitud fuera del rango del producto
        Entrada: VP2 (4,10–4,70 m) con longitud 5,00 m
        Esperado: error «VP2 se fabrica entre 4.10 y 4.70 m»; no se guarda"""
        r = self.sin_error_servidor(self.enviar_pedido(lineas=(("VP2", "5.00", "28"),)))
        self.assertContains(r, "se fabrica entre")
        self.assertFalse(Pedido.objects.exists())

    def test_06_longitud_negativa_o_cero(self):
        """CP-HU01-06 | Validación de entrada | Caja negra
        Longitud negativa o cero en un producto sin rango (placa LAM)
        Entrada: LAM con −2,50 m y con 0,00 m
        Esperado: ambas se rechazan por longitud no positiva"""
        for lon in ("-2.50", "0"):
            with self.subTest(longitud=lon):
                r = self.sin_error_servidor(self.enviar_pedido(lineas=(("LAM", lon, "40"),)))
                self.assertEqual(r.status_code, 200)
                self.assertFalse(Pedido.objects.exists())

    def test_07_longitud_mayor_que_la_pista(self):
        """CP-HU01-07 | Validación de entrada | Caja negra
        Longitud imposible de fabricar (mayor que la pista)
        Entrada: LAM de 200,00 m (la pista 7 mide 184,8 m)
        Esperado: se rechaza; no se puede prometer una fecha para algo que no cabe"""
        r = self.sin_error_servidor(self.enviar_pedido(lineas=(("LAM", "200.00", "4"),)))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Pedido.objects.exists())

    def test_08_cantidad_cero_o_negativa(self):
        """CP-HU01-08 | Validación de entrada | Caja negra
        Cantidad de piezas cero o negativa
        Entrada: cantidad 0 y cantidad −5
        Esperado: se rechazan; no se crea el pedido"""
        for cant in ("0", "-5"):
            with self.subTest(cantidad=cant):
                r = self.sin_error_servidor(self.enviar_pedido(lineas=(("LH 16/60", "4.33", cant),)))
                self.assertEqual(r.status_code, 200)
                self.assertFalse(Pedido.objects.exists())

    def test_09_tipos_invalidos(self):
        """CP-HU01-09 | Validación de entrada | Caja negra
        Tipos de dato incorrectos en longitud y cantidad
        Entrada: longitud='cuatro', cantidad='veinte'
        Esperado: mensajes «Introduzca un número»; no se guarda"""
        r = self.sin_error_servidor(self.enviar_pedido(lineas=(("LH 16/60", "cuatro", "veinte"),)))
        self.assertContains(r, "número")
        self.assertFalse(Pedido.objects.exists())

    def test_10_fecha_solicitada_anterior(self):
        """CP-HU01-10 | Validación de entrada | Caja negra
        Fecha solicitada anterior a la confirmación
        Entrada: confirmación hoy, solicitada ayer
        Esperado: error «no puede ser anterior a la confirmación»"""
        r = self.sin_error_servidor(self.enviar_pedido(solicitada=self.dias(-1)))
        self.assertContains(r, "no puede ser anterior")
        self.assertFalse(Pedido.objects.exists())

    def test_11_sin_lineas(self):
        """CP-HU01-11 | Validación de entrada | Caja negra
        Pedido sin líneas
        Entrada: cabecera completa y ninguna línea
        Esperado: se exige al menos una línea"""
        datos = self.datos_pedido(lineas=())
        r = self.sin_error_servidor(self.client.post(reverse("pedidos:crear"), datos))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Pedido.objects.exists())

    def test_12_longitud_tres_decimales(self):
        """CP-HU01-12 | Validación de entrada | Caja negra
        Precisión de la longitud (centímetros)
        Entrada: longitud 4,333 m
        Esperado: se rechaza; la longitud admite como máximo 2 decimales"""
        r = self.sin_error_servidor(self.enviar_pedido(lineas=(("LH 16/60", "4.333", "20"),)))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Pedido.objects.exists())

    def test_13_fecha_invalida(self):
        """CP-HU01-13 | Validación de entrada | Caja negra
        Fecha con formato inválido
        Entrada: fecha_solicitada='31/02/2026'
        Esperado: error de fecha; no se guarda ni se produce un error del servidor"""
        datos = self.datos_pedido()
        datos["fecha_solicitada"] = "31/02/2026"
        r = self.sin_error_servidor(self.client.post(reverse("pedidos:crear"), datos))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Pedido.objects.exists())


class HU02PromesaEntregaTest(MatrizTest):
    def test_01_no_se_compromete_antes_de_lo_factible(self):
        """CP-HU02-01 | Precisión del algoritmo | Caja negra
        Fecha comprometida anterior a la factible
        Entrada: losa de 1 corrida; el usuario elige comprometer mañana (factible: vaciado + 3 días hábiles)
        Esperado: el sistema corrige a la fecha factible y lo advierte"""
        self.stock_mp()
        self.entrar("comercial")
        datos = self.datos_pedido()
        datos["fecha_comprometida"] = self.dias(1).isoformat()
        self.client.post(reverse("pedidos:crear"), datos)
        self.assertEqual(Pedido.objects.get().fecha_comprometida, self.habiles(3, self.manana_habil()))

    def test_02_se_respeta_fecha_posterior(self):
        """CP-HU02-02 | Comportamiento de la interfaz | Caja negra
        El usuario compromete una fecha posterior a la factible
        Entrada: factible a los 4 días hábiles; elegida dentro de 10 días
        Esperado: se guarda la fecha elegida"""
        self.stock_mp()
        self.entrar("comercial")
        datos = self.datos_pedido()
        datos["fecha_comprometida"] = self.dias(10).isoformat()
        self.client.post(reverse("pedidos:crear"), datos)
        self.assertEqual(Pedido.objects.get().fecha_comprometida, self.dias(10))

    def test_03_stock_justo(self):
        """CP-HU02-03 | Precisión del algoritmo | Unitaria
        Límite del saldo disponible de vigueta
        Entrada: 140 piezas en el patio; pedidos de 140 y de 141 piezas
        Esperado: 140 → de stock en 24 h; 141 → a producción"""
        inv.entrada_pt(self.prod["VP2"], "4.30", 140, "F1")
        linea = lambda n: [{"producto": self.prod["VP2"], "longitud": Decimal("4.30"), "cantidad": n}]
        self.assertTrue(ped.promesa_entrega(linea(140), self.hoy)["stock"][0])
        r = ped.promesa_entrega(linea(141), self.hoy)
        self.assertFalse(r["stock"][0])
        self.assertGreater(r["fecha"], self.dias(1))

    def test_04_stock_reservado(self):
        """CP-HU02-04 | Precisión del algoritmo | Integración
        El saldo ya prometido a otro pedido no se vuelve a prometer
        Entrada: 140 en patio; pedido A de 100 de stock; pedido B de 100
        Esperado: B no puede atenderse de stock (disponible 40)"""
        inv.entrada_pt(self.prod["VP2"], "4.30", 140, "F1")
        cli = Cliente.objects.create(codigo="CLI-1")
        a = Pedido.objects.create(codigo="SO900601", cliente=cli, fecha_solicitada=self.dias(1))
        LineaPedido.objects.create(pedido=a, producto=self.prod["VP2"], longitud_m=Decimal("4.30"), cantidad=100)
        ped.comprometer(a)
        self.assertTrue(a.lineas.get().atender_de_stock)
        r = ped.promesa_entrega([{"producto": self.prod["VP2"], "longitud": Decimal("4.30"), "cantidad": 100}], self.hoy)
        self.assertFalse(r["stock"][0])

    def test_05_varias_lineas_misma_longitud(self):
        """CP-HU02-05 | Precisión del algoritmo | Unitaria
        Dos líneas del mismo pedido compiten por el mismo saldo
        Entrada: 140 en patio; líneas de 100 y 100 de VP2 4,30 m
        Esperado: solo la primera se atiende de stock"""
        inv.entrada_pt(self.prod["VP2"], "4.30", 140, "F1")
        l = {"producto": self.prod["VP2"], "longitud": Decimal("4.30"), "cantidad": 100}
        r = ped.promesa_entrega([dict(l), dict(l)], self.hoy)
        self.assertEqual((r["stock"][0], r["stock"][1]), (True, False))


class HU03CapacidadTest(MatrizTest):
    def setUp(self):
        self.entrar("comercial")

    def test_01_ocupacion_14_dias(self):
        """CP-HU03-01 | Comportamiento de la interfaz | Caja negra
        Tablero de ocupación de pistas
        Entrada: una corrida de VP1 mañana en la pista 5
        Esperado: la grilla muestra 7 pistas × 14 días y la celda ocupada con «VP1»"""
        self.corrida("VP1", 5, fecha=self.dias(1), piezas=((3.0, 50),))
        r = self.client.get(reverse("pedidos:capacidad"))
        self.assertEqual(len(r.context["filas"]), 7)
        self.assertEqual(len(r.context["dias"]), 14)
        self.assertContains(r, "VP1")

    def test_02_consulta_valida(self):
        """CP-HU03-02 | Precisión del algoritmo | Caja negra
        Consulta rápida de fecha factible
        Entrada: LH 16/60, 4,33 m × 40 piezas
        Esperado: muestra la fecha factible (vaciado mañana + 3 días hábiles) sin crear ningún pedido"""
        self.stock_mp()
        r = self.client.post(reverse("pedidos:capacidad"),
                             {"producto": self.prod["LH 16/60"].pk, "longitud": "4.33", "cantidad": "40"})
        self.assertEqual(r.context["resultado"]["fecha"], self.habiles(3, self.manana_habil()))
        self.assertFalse(Pedido.objects.exists())

    def test_03_consulta_entradas_invalidas(self):
        """CP-HU03-03 | Validación de entrada | Caja negra
        Consulta con datos inválidos
        Entrada: cantidad 0; longitud fuera de rango (VP2 de 6,00 m); longitud vacía
        Esperado: el formulario muestra el error y no calcula fecha"""
        casos = [("LH 16/60", "4.33", "0"), ("VP2", "6.00", "28"), ("LH 16/60", "", "10")]
        for prod, lon, cant in casos:
            with self.subTest(prod=prod, lon=lon, cant=cant):
                r = self.sin_error_servidor(self.client.post(reverse("pedidos:capacidad"),
                                                             {"producto": self.prod[prod].pk, "longitud": lon, "cantidad": cant}))
                self.assertIsNone(r.context["resultado"])

    def test_04_consulta_no_reserva(self):
        """CP-HU03-04 | Integridad de datos | Integración
        Consultar no consume capacidad
        Entrada: la misma consulta dos veces seguidas
        Esperado: ambas devuelven la misma fecha"""
        datos = {"producto": self.prod["LH 16/60"].pk, "longitud": "4.33", "cantidad": "40"}
        f1 = self.client.post(reverse("pedidos:capacidad"), datos).context["resultado"]["fecha"]
        f2 = self.client.post(reverse("pedidos:capacidad"), datos).context["resultado"]["fecha"]
        self.assertEqual(f1, f2)


class HU04EstadoPedidosTest(MatrizTest):
    def pedido(self, codigo, comprometida, confirmacion=None):
        cli, _ = Cliente.objects.get_or_create(codigo="CLI-4")
        p = Pedido.objects.create(codigo=codigo, cliente=cli, fecha_confirmacion=confirmacion or self.dias(-10),
                                  fecha_solicitada=comprometida, fecha_comprometida=comprometida)
        l = LineaPedido.objects.create(pedido=p, producto=self.prod["VP1"], longitud_m=Decimal("3.00"), cantidad=14,
                                       atender_de_stock=True)
        return self.reservado(p), l

    def test_01_limite_vencimiento(self):
        """CP-HU04-01 | Precisión del algoritmo | Unitaria
        Límite del atraso de un pedido abierto
        Entrada: comprometido hoy; comprometido ayer
        Esperado: hoy → no atrasado; ayer → atrasado 1 día"""
        hoy, _ = self.pedido("SO900701", self.hoy)
        ayer, _ = self.pedido("SO900702", self.dias(-1))
        self.assertFalse(hoy.atrasado)
        self.assertEqual(ayer.dias_atraso(), 1)

    def test_02_limite_despacho(self):
        """CP-HU04-02 | Precisión del algoritmo | Integración
        Límite del atraso al despachar
        Entrada: despacho el mismo día comprometido y despacho un día después
        Esperado: el primero a tiempo; el segundo atrasado 1 día"""
        inv.entrada_pt(self.prod["VP1"], "3.00", 28, "F1")
        a, la = self.pedido("SO900703", self.dias(-3))
        b, lb = self.pedido("SO900704", self.dias(-3))
        ped.registrar_despacho(a, {la.pk: 14}, fecha=self.dias(-3))
        ped.registrar_despacho(b, {lb.pk: 14}, fecha=self.dias(-2))
        a.refresh_from_db(), b.refresh_from_db()
        self.assertTrue(a.cumplio_comprometida)
        self.assertEqual((b.atrasado, b.dias_atraso()), (True, 1))

    def test_03_indicador_cumplimiento(self):
        """CP-HU04-03 | Precisión del algoritmo | Unitaria
        Porcentaje de cumplimiento y atraso medio
        Entrada: 3 pedidos despachados: 2 a tiempo y 1 con 3 días de atraso
        Esperado: 66,7 % a tiempo; atraso medio 1,00 día"""
        inv.entrada_pt(self.prod["VP1"], "3.00", 42, "F1")
        for codigo, entrega in (("SO900711", -5), ("SO900712", -5), ("SO900713", -2)):
            p, l = self.pedido(codigo, self.dias(-5))
            ped.registrar_despacho(p, {l.pk: 14}, fecha=self.dias(entrega))
        ind = ped.indicadores_cumplimiento()
        self.assertEqual(ind["pct_comprometida"], 66.7)
        self.assertEqual(ind["atraso_medio"], 1.0)

    def test_04_filtro_atrasados(self):
        """CP-HU04-04 | Comportamiento de la interfaz | Caja negra
        Filtro «Solo atrasados» de la lista de pedidos
        Entrada: un pedido vencido y otro a tiempo; filtro activado
        Esperado: la lista muestra solo el vencido con la etiqueta «Atrasado»"""
        self.pedido("SO900721", self.dias(-2))
        self.pedido("SO900722", self.dias(5))
        self.entrar("comercial")
        r = self.client.get(reverse("pedidos:lista"), {"atrasados": "1"})
        self.assertContains(r, "SO900721")
        self.assertNotContains(r, "SO900722")
        self.assertContains(r, "Atrasado")

    def test_05_busqueda(self):
        """CP-HU04-05 | Comportamiento de la interfaz | Caja negra
        Búsqueda por código SO o cliente
        Entrada: q=900731
        Esperado: aparece solo el pedido buscado"""
        self.pedido("SO900731", self.dias(5))
        self.pedido("SO900732", self.dias(5))
        self.entrar("comercial")
        r = self.client.get(reverse("pedidos:lista"), {"q": "900731"})
        self.assertContains(r, "SO900731")
        self.assertNotContains(r, "SO900732")


class HU18DespachoTest(MatrizTest):
    def setUp(self):
        cli = Cliente.objects.create(codigo="CLI-18")
        self.p = Pedido.objects.create(codigo="SO901800", cliente=cli, fecha_confirmacion=self.dias(-3),
                                       fecha_solicitada=self.dias(1), fecha_comprometida=self.dias(1))
        self.l = LineaPedido.objects.create(pedido=self.p, producto=self.prod["VP1"], longitud_m=Decimal("3.00"),
                                            cantidad=28, atender_de_stock=True)
        inv.entrada_pt(self.prod["VP1"], "3.00", 20, "F1")
        self.reservado(self.p)
        self.entrar("despacho")

    def despachar(self, cantidad, fecha=None):
        return self.sin_error_servidor(self.client.post(reverse("pedidos:despachar", args=[self.p.pk]), {
            "fecha": (fecha or self.hoy).isoformat() if not isinstance(fecha, str) else fecha,
            "guia": "ABC-1", f"l_{self.l.pk}": cantidad}))

    def test_01_mas_que_el_patio(self):
        """CP-HU18-01 | Validación de entrada | Caja negra
        Despachar más de lo que hay en el patio
        Entrada: 25 piezas con 20 en el patio
        Esperado: mensaje «No hay suficiente…»; el saldo sigue en 20"""
        r = self.despachar("25")
        self.assertContains(r, "No hay suficiente")
        self.assertEqual(inv.saldo_pt(self.prod["VP1"], "3.00"), 20)

    def test_02_mas_que_lo_pendiente(self):
        """CP-HU18-02 | Validación de entrada | Caja negra
        Despachar más de lo pendiente del pedido
        Entrada: 30 piezas de una línea de 28 (con 40 en patio)
        Esperado: se rechaza; no se descuenta nada"""
        inv.entrada_pt(self.prod["VP1"], "3.00", 20, "F2")
        r = self.despachar("30")
        self.assertContains(r, "solo quedan")
        self.assertEqual(inv.saldo_pt(self.prod["VP1"], "3.00"), 40)

    def test_03_texto_y_negativos(self):
        """CP-HU18-03 | Validación de entrada | Caja negra
        Cantidad con texto o negativa
        Entrada: 'diez' y −5
        Esperado: mensaje claro en español, sin error del servidor y sin despacho"""
        for valor in ("diez", "-5"):
            with self.subTest(valor=valor):
                r = self.despachar(valor)
                self.assertEqual(r.status_code, 200)
                self.assertNotContains(r, "invalid literal")
                self.assertFalse(self.p.despachos.exists())

    def test_04_todo_en_cero(self):
        """CP-HU18-04 | Validación de entrada | Caja negra
        Despacho sin cantidades
        Entrada: 0 en todas las líneas
        Esperado: «Indique al menos una cantidad a despachar»"""
        self.assertContains(self.despachar("0"), "al menos una cantidad")

    def test_05_despacho_parcial(self):
        """CP-HU18-05 | Integridad de datos | Integración
        Despacho parcial
        Entrada: 20 de 28 piezas
        Esperado: saldo del patio 0; pedido no despachado; pendiente 8"""
        r = self.despachar("20")
        self.assertEqual(r.status_code, 302)
        self.p.refresh_from_db()
        self.assertNotEqual(self.p.estado, Pedido.DESPACHADO)
        self.assertEqual(self.l.pendiente_despachar, 8)
        self.assertEqual(inv.saldo_pt(self.prod["VP1"], "3.00"), 0)

    def test_06_fecha_anterior_a_confirmacion(self):
        """CP-HU18-06 | Validación de entrada | Caja negra
        Fecha de despacho anterior a la confirmación del pedido
        Entrada: confirmado hace 3 días; despacho con fecha de hace 10 días
        Esperado: se rechaza la fecha; no se registra el despacho"""
        r = self.despachar("10", fecha=self.dias(-10))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(self.p.despachos.exists())

    def test_07_fecha_futura(self):
        """CP-HU18-07 | Validación de entrada | Caja negra
        Fecha de despacho futura
        Entrada: fecha = mañana
        Esperado: se rechaza; solo se registra lo que ya salió"""
        r = self.despachar("10", fecha=self.dias(1))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(self.p.despachos.exists())

    def test_08_fecha_mal_formada(self):
        """CP-HU18-08 | Validación de entrada | Caja negra
        Fecha de despacho con formato inválido
        Entrada: fecha='ayer'
        Esperado: mensaje de fecha inválida, sin error del servidor"""
        r = self.despachar("10", fecha="ayer")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(self.p.despachos.exists())
