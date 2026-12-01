"""Matriz de pruebas — Tablero, roles, administración, trazabilidad y reportes (HU-09, HU-19 a HU-23)."""
from decimal import Decimal
from io import BytesIO

from django.urls import reverse

from apps.catalogo.models import Parametro
from apps.cuentas.models import Auditoria
from apps.pedidos.models import Cliente, LineaPedido, Pedido
from apps.produccion import servicios as prod
from apps.produccion.models import Ensayo

from .matriz import MatrizTest


class HU09TableroTest(MatrizTest):
    def test_01_valor_evitable(self):
        """CP-HU09-01 | Precisión del algoritmo | Integración
        Pérdida evitable valorizada
        Entrada: corrida VP2 cerrada con 59,4 m/hilera de remanente (mínimo 1,70 m), 14 hileras
        Esperado: evitable = (59,4 − 1,7) × 14 = 807,8 m; valor = 807,8 × 13,58 = 10.969,92 Bs"""
        self.stock_mp()
        prod.cerrar_corrida(self.corrida("VP2", 4), {}, Decimal("59.4"))
        from apps.reportes import indicadores

        t = indicadores.tablero(self.hoy.year)
        self.assertEqual(t["rem"]["evit"], Decimal("807.80"))
        self.assertEqual(t["valor"]["remanente_evitable"].quantize(Decimal("0.01")), Decimal("10969.92"))

    def test_02_exportar_excel(self):
        """CP-HU09-02 | Comportamiento de la interfaz | Caja negra
        Exportación de la línea base a Excel
        Entrada: botón «Exportar» de la pestaña Línea base 2025
        Esperado: archivo .xlsx con las hojas Remanente por familia, Remanente por mes, Cambios, Existencias y Valor"""
        from openpyxl import load_workbook

        self.entrar("gerencia")
        r = self.client.get(reverse("reportes:linea_base"), {"exportar": "xlsx"})
        libro = load_workbook(BytesIO(r.content))
        self.assertEqual(libro.sheetnames, ["Remanente por familia", "Remanente por mes", "Cambios", "Existencias", "Valor"])

    def test_03_anio_sin_datos(self):
        """CP-HU09-03 | Validación de entrada | Caja negra
        Año sin producción y año mal escrito
        Entrada: ?anio=2030 y ?anio=dosmil
        Esperado: el tablero se muestra vacío o con el año por defecto, sin error del servidor"""
        self.entrar("gerencia")
        for anio in ("2030", "dosmil"):
            with self.subTest(anio=anio):
                self.sin_error_servidor(self.client.get(reverse("reportes:linea_base"), {"anio": anio}))


class HU19ConsultaTest(MatrizTest):
    def test_01_solo_lectura(self):
        """CP-HU19-01 | Validación de entrada | Caja negra
        Gerencia General solo lee
        Entrada: usuario consulta abre el tablero y luego intenta registrar un pedido y un ingreso
        Esperado: tablero 200; pedido e ingreso 403"""
        self.entrar("consulta")
        self.assertEqual(self.client.get(reverse("reportes:tablero")).status_code, 200)
        self.assertEqual(self.client.post(reverse("pedidos:crear"), self.datos_pedido()).status_code, 403)
        self.assertEqual(self.client.get(reverse("inventario:ingreso")).status_code, 403)
        self.assertFalse(Pedido.objects.exists())


    def test_02_inicio_de_consulta(self):
        """CP-HU19-02 | Comportamiento de la interfaz | Caja negra
        Pantalla de inicio de Gerencia General
        Entrada: usuario consulta abre el inicio
        Esperado: ve sus indicadores de solo lectura y no el aviso «no tiene un rol asignado»"""
        self.entrar("consulta")
        r = self.client.get(reverse("inicio"))
        self.assertNotContains(r, "no tiene un rol asignado")
        self.assertContains(r, "Pedidos a tiempo")

    def test_03_usuario_sin_rol(self):
        """CP-HU19-03 | Comportamiento de la interfaz | Caja negra
        Usuario creado sin rol
        Entrada: usuario nuevo sin grupo abre el inicio
        Esperado: aviso «Su usuario no tiene un rol asignado» y ningún menú operativo"""
        from django.contrib.auth.models import User

        User.objects.create_user("nuevo", password="clave-segura-2026")
        self.client.login(username="nuevo", password="clave-segura-2026")
        r = self.client.get(reverse("inicio"))
        self.assertContains(r, "no tiene un rol asignado")
        self.assertNotContains(r, "Nuevo pedido confirmado")


class HU20AdministracionTest(MatrizTest):
    def test_01_parametro_texto(self):
        """CP-HU20-01 | Validación de entrada | Caja negra
        Parámetro con texto
        Entrada: cambio-maquina-h = 'hora y media'
        Esperado: mensaje «Valor inválido»; el parámetro no cambia"""
        self.entrar("admin")
        p = Parametro.objects.get(clave="cambio-maquina-h")
        r = self.client.post(reverse("catalogo:parametros"), {f"p_{p.pk}": "hora y media"}, follow=True)
        self.assertContains(r, "Valor inválido")
        p.refresh_from_db()
        self.assertEqual(p.valor, Decimal("1.5"))

    def test_02_parametro_negativo(self):
        """CP-HU20-02 | Validación de entrada | Caja negra
        Parámetro negativo
        Entrada: cambio-molde-h = −0,5
        Esperado: se rechaza; los tiempos y costos no pueden ser negativos"""
        self.entrar("admin")
        p = Parametro.objects.get(clave="cambio-molde-h")
        self.client.post(reverse("catalogo:parametros"), {f"p_{p.pk}": "-0.5"})
        p.refresh_from_db()
        self.assertEqual(p.valor, Decimal("0.5"))

    def test_03_parametro_decimal_con_coma(self):
        """CP-HU20-03 | Comportamiento de la interfaz | Caja negra
        Separador decimal con coma
        Entrada: cambio-maquina-h = '1,75'
        Esperado: se guarda 1,75"""
        self.entrar("admin")
        p = Parametro.objects.get(clave="cambio-maquina-h")
        self.client.post(reverse("catalogo:parametros"), {f"p_{p.pk}": "1,75"})
        p.refresh_from_db()
        self.assertEqual(p.valor, Decimal("1.75"))

    def test_06_parametros_mayores_que_mil(self):
        """CP-HU20-06 | Comportamiento de la interfaz | Caja negra
        Parámetros de mil o más (2.272,75 ml por corrida; 20.100 ml de stock de seguridad)
        Entrada: abrir la pantalla y guardar sin cambios; luego escribir «20.500» y «2.300,5»
        Esperado: los valores se muestran sin separador de miles y se guardan sin «Valor inválido»; 20.500 → 20500 y 2.300,5 → 2300,5"""
        self.entrar("admin")
        r = self.client.get(reverse("catalogo:parametros"))
        self.assertContains(r, 'value="2272.75"')
        datos = {f"p_{p.pk}": f"{p.valor.normalize():f}" for p in Parametro.objects.all()}
        r = self.client.post(reverse("catalogo:parametros"), datos, follow=True)
        self.assertNotContains(r, "Valor inválido")
        ss, ml = Parametro.objects.get(clave="ss-vigueta-ml"), Parametro.objects.get(clave="ml-por-corrida-vigueta")
        self.client.post(reverse("catalogo:parametros"), {f"p_{ss.pk}": "20.500", f"p_{ml.pk}": "2.300,5"})
        ss.refresh_from_db(), ml.refresh_from_db()
        self.assertEqual((ss.valor, ml.valor), (Decimal("20500"), Decimal("2300.5")))

    def test_04_gerencia_no_edita(self):
        """CP-HU20-04 | Validación de entrada | Caja negra
        Gerencia ve los parámetros pero no los modifica
        Entrada: usuario gerencia envía un cambio
        Esperado: el valor no cambia"""
        self.entrar("gerencia")
        p = Parametro.objects.get(clave="cambio-maquina-h")
        self.client.post(reverse("catalogo:parametros"), {f"p_{p.pk}": "9"})
        p.refresh_from_db()
        self.assertEqual(p.valor, Decimal("1.5"))

    def test_05_auditoria(self):
        """CP-HU20-05 | Integridad de datos | Integración
        Registro de auditoría de un cambio de parámetro
        Entrada: el administrador cambia nivel-servicio a 0,90
        Esperado: la auditoría guarda usuario admin, acción «modificar» y el registro"""
        self.entrar("admin")
        p = Parametro.objects.get(clave="nivel-servicio")
        self.client.post(reverse("catalogo:parametros"), {f"p_{p.pk}": "0.90"})
        a = Auditoria.objects.get(modelo="parámetro", objeto_id=str(p.pk))
        self.assertEqual((a.usuario.username, a.accion), ("admin", "modificar"))


class HU21IngresoTest(MatrizTest):
    def test_01_credenciales_incorrectas(self):
        """CP-HU21-01 | Validación de entrada | Caja negra
        Contraseña incorrecta y usuario inexistente
        Entrada: gerencia / clave-mala; fantasma / pretensa2026
        Esperado: «Usuario o contraseña incorrectos»; no se inicia sesión"""
        for u, c in (("gerencia", "clave-mala"), ("fantasma", "pretensa2026")):
            with self.subTest(usuario=u):
                r = self.client.post(reverse("cuentas:login"), {"username": u, "password": c})
                self.assertContains(r, "incorrectos")
                self.assertNotIn("_auth_user_id", self.client.session)

    def test_02_cerrar_sesion(self):
        """CP-HU21-02 | Comportamiento de la interfaz | Caja negra
        Cerrar sesión
        Entrada: botón «Salir» y luego abrir la lista de pedidos
        Esperado: redirige al ingreso"""
        self.entrar("comercial")
        self.client.post(reverse("cuentas:logout"))
        r = self.client.get(reverse("pedidos:lista"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("cuentas:login"), r["Location"])

    def test_03_redireccion_segura(self):
        """CP-HU21-03 | Validación de entrada | Caja negra
        Redirección externa tras el ingreso
        Entrada: ingresar con next=https://sitio-externo.com
        Esperado: el sistema ignora el destino externo y va al inicio"""
        r = self.client.post(reverse("cuentas:login") + "?next=https://sitio-externo.com",
                             {"username": "comercial", "password": "pretensa2026", "next": "https://sitio-externo.com"})
        self.assertNotIn("sitio-externo", r["Location"])


class HU22TrazabilidadTest(MatrizTest):
    def setUp(self):
        self.stock_mp()
        cli = Cliente.objects.create(codigo="CLI-22")
        self.p = Pedido.objects.create(codigo="SO902200", cliente=cli, fecha_solicitada=self.dias(2), fecha_comprometida=self.dias(2))
        l = LineaPedido.objects.create(pedido=self.p, producto=self.prod["VP2"], longitud_m=Decimal("4.50"), cantidad=168)
        self.c = self.corrida("VP2", 4)
        self.c.piezas.filter(longitud_m=Decimal("4.50")).update(linea_pedido=l)
        prod.cerrar_corrida(self.c, {}, Decimal("59.4"))
        Ensayo.objects.create(corrida=self.c, edad="24h", fecha=self.dias(1), resistencia_mpa=Decimal("24"))
        self.entrar("gerencia")

    def test_01_cadena_completa(self):
        """CP-HU22-01 | Integridad de datos | Integración
        Pedido → corrida → lotes → ensayo
        Entrada: buscar SO902200
        Esperado: muestra la corrida, los lotes de cemento, arena, grava y acero, y el ensayo de 24 MPa"""
        r = self.client.get(reverse("reportes:trazabilidad"), {"q": "SO902200"})
        for texto in (self.c.codigo, "CEM-", "ARE-", "GRA-", "ACE-", "24"):
            self.assertContains(r, texto)

    def test_02_busquedas_limite(self):
        """CP-HU22-02 | Validación de entrada | Caja negra
        Búsquedas inexistentes, en minúsculas y con valores extremos
        Entrada: SO000000; código de corrida en minúsculas; 99999999999999999999; «'; DROP TABLE»
        Esperado: mensaje «No se encontró…» o el resultado correcto; nunca error del servidor"""
        for q in ("SO000000", self.c.codigo.lower(), "99999999999999999999", "'; DROP TABLE pedidos_pedido; --"):
            with self.subTest(q=q):
                self.sin_error_servidor(self.client.get(reverse("reportes:trazabilidad"), {"q": q}))
        self.assertContains(self.client.get(reverse("reportes:trazabilidad"), {"q": self.c.codigo.lower()}), "Lotes de materia prima")
        self.assertTrue(Pedido.objects.filter(codigo="SO902200").exists())

    def test_03_pdf(self):
        """CP-HU22-03 | Comportamiento de la interfaz | Caja negra
        Exportación de la trazabilidad a PDF
        Entrada: SO902200, formato PDF
        Esperado: archivo PDF válido"""
        r = self.client.get(reverse("reportes:trazabilidad"), {"q": "SO902200", "formato": "pdf"})
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))


class HU23ReportesTest(MatrizTest):
    def setUp(self):
        self.stock_mp()
        prod.cerrar_corrida(self.corrida("VP2", 4), {}, Decimal("59.4"))
        self.entrar("gerencia")

    def test_01_formatos(self):
        """CP-HU23-01 | Comportamiento de la interfaz | Caja negra
        Formatos de los seis reportes
        Entrada: programa, parte diario (PDF y Excel), kárdex de MP y de PT, pedidos
        Esperado: cada uno devuelve un PDF o un Excel válido"""
        casos = [(reverse("reportes:programa_pdf"), {}, b"%PDF"),
                 (reverse("reportes:parte_diario"), {"fecha": self.hoy.isoformat()}, b"%PDF"),
                 (reverse("reportes:parte_diario"), {"fecha": self.hoy.isoformat(), "formato": "xlsx"}, b"PK"),
                 (reverse("reportes:kardex_mp"), {}, b"PK"), (reverse("reportes:kardex_pt"), {}, b"PK"),
                 (reverse("reportes:pedidos_pdf"), {}, b"%PDF")]
        for url, params, firma in casos:
            with self.subTest(url=url, params=params):
                self.assertTrue(self.client.get(url, params).content.startswith(firma))

    def test_02_parametros_invalidos(self):
        """CP-HU23-02 | Validación de entrada | Caja negra
        Fechas inválidas o invertidas en los reportes
        Entrada: parte diario con fecha='ayer'; programa con hasta anterior a desde
        Esperado: el reporte se genera (fecha por defecto o vacío) sin error del servidor"""
        self.sin_error_servidor(self.client.get(reverse("reportes:parte_diario"), {"fecha": "ayer"}))
        self.sin_error_servidor(self.client.get(reverse("reportes:programa_pdf"),
                                                {"desde": self.hoy.isoformat(), "hasta": self.dias(-7).isoformat()}))

    def test_03_parte_diario_contenido(self):
        """CP-HU23-03 | Integridad de datos | Integración
        Contenido del parte diario en Excel
        Entrada: parte del día con la corrida VP2 cerrada
        Esperado: la hoja Corridas tiene la corrida con 1.478,4 ml y 831,6 m de remanente"""
        from openpyxl import load_workbook

        r = self.client.get(reverse("reportes:parte_diario"), {"fecha": self.hoy.isoformat(), "formato": "xlsx"})
        fila = list(load_workbook(BytesIO(r.content))["Corridas"].iter_rows(min_row=2, values_only=True))[0]
        self.assertAlmostEqual(fila[6], 1478.4, places=2)
        self.assertAlmostEqual(fila[8], 831.6, places=2)
