"""Pruebas de caja negra en el navegador y captura de evidencias (Playwright + Chromium).

Uso:  python docs/pruebas/evidencias.py <url_base> <ids.json> <carpeta_salida> <antes|despues>

- «antes»: ejecuta los escenarios de los defectos encontrados sobre el código sin corregir.
- «despues»: repite los mismos escenarios sobre el código corregido y, además, los casos exitosos de cada historia.
Guarda una captura por escenario y un resultados_<fase>.json con lo que mostró el sistema.
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE, IDS, SALIDA, FASE = sys.argv[1], json.loads(Path(sys.argv[2]).read_text()), Path(sys.argv[3]), sys.argv[4]
SALIDA.mkdir(parents=True, exist_ok=True)
CLAVE = "pretensa2026"
HOY = datetime.now()
resultados = []


def observar(page):
    texto = page.inner_text("body")[:4000]
    return {
        "titulo_pagina": page.title(),
        "error_servidor": "Traceback" in texto or "Server Error" in texto or page.title().endswith("Error"),
        "mensajes": [m.strip() for m in page.locator(".alert").all_inner_texts()][:4],
        "errores_formulario": [e.strip() for e in page.locator(".text-danger.small, .errorlist li").all_inner_texts() if e.strip()][:6],
    }


class Escenario:
    def __init__(self, navegador, usuario):
        self.ctx = navegador.new_context(viewport={"width": 1366, "height": 820}, locale="es-BO")
        self.page = self.ctx.new_page()
        if usuario:
            self.page.goto(f"{BASE}/cuentas/ingresar/")
            self.page.fill("#id_username", usuario)
            self.page.fill("#id_password", CLAVE)
            self.page.click("button:has-text('Ingresar')")
            self.page.wait_for_load_state()

    def ir(self, ruta):
        r = self.page.goto(BASE + ruta)
        self.page.wait_for_load_state()
        return r.status if r else None

    def clic(self, texto):
        self.page.click(f"button:has-text('{texto}')")
        self.page.wait_for_load_state()

    def captura(self, ident, titulo, completa=False, estado=None):
        archivo = f"{FASE}_{ident}.png"
        self.page.screenshot(path=str(SALIDA / archivo), full_page=completa)
        resultados.append({"id": ident, "titulo": titulo, "fase": FASE, "url": self.page.url.replace(BASE, ""),
                           "estado_http": estado, "captura": archivo, **observar(self.page)})

    def cerrar(self):
        self.ctx.close()


def escenario(navegador, usuario, funcion):
    e = Escenario(navegador, usuario)
    try:
        funcion(e)
    except Exception as exc:  # se registra y se sigue con el siguiente
        resultados.append({"id": funcion.__name__, "fase": FASE, "excepcion": repr(exc)[:300]})
    finally:
        e.cerrar()


# ---------------------------------------------------------------------------
# Escenarios de los defectos (se ejecutan antes y después de corregir)
# ---------------------------------------------------------------------------

def bug01_longitud_negativa(e):
    e.ir("/pedidos/nuevo/")
    e.page.fill("#id_codigo", "SO990001")
    e.page.fill("#id_cliente_codigo", "CLI-0042")
    e.page.fill("#id_fecha_solicitada", (HOY + timedelta(days=15)).strftime("%Y-%m-%d"))
    e.page.select_option("#id_lineas-0-producto", label="LAM")
    e.page.fill("#id_lineas-0-longitud_m", "-2.50")
    e.page.fill("#id_lineas-0-cantidad", "40")
    e.clic("Verificar capacidad")
    e.captura("BUG-01", "Pedido de placa LAM con longitud −2,50 m", completa=True)


def bug03_orden_negativa(e):
    e.ir("/inventario/ordenes-compra/")
    e.page.fill("#id_codigo", "OC-EV-01")
    e.page.select_option("#id_insumo", label="Cemento (kg)")
    e.page.select_option("#id_proveedor", label="SOBOCE")
    e.page.fill("#id_cantidad", "-100")
    e.page.fill("#id_fecha_pedido", (HOY + timedelta(days=5)).strftime("%Y-%m-%d"))
    e.clic("Registrar")
    e.captura("BUG-03", "Orden de compra con cantidad −100 y fecha futura")


def bug04_tablero_anio(e):
    s = e.ir("/reportes/tablero/?anio=dosmil")
    e.captura("BUG-04", "Tablero con el año escrito como texto (?anio=dosmil)", estado=s)


def bug06_cierre_excede(e):
    e.ir(f"/produccion/corridas/{IDS['cierre']}/cerrar/")
    e.page.fill("#id_remanente_por_hilera", "70")
    e.clic("Cerrar corrida")
    e.captura("BUG-06", "Cierre con piezas (105,6 m) + remanente (70 m) mayores que la pista de 165 m", completa=True)


def bug07_ensayo_negativo(e):
    e.ir(f"/produccion/corridas/{IDS['ensayo']}/")
    e.page.select_option("#id_edad", label="24 horas")
    e.page.fill("#id_resistencia_mpa", "-5")
    e.clic("Registrar ensayo")
    e.captura("BUG-07", "Ensayo de resistencia con −5 MPa")


def bug08_ingreso_futuro(e):
    e.ir("/inventario/ingreso/")
    e.page.select_option("#id_insumo", label="Cemento (kg)")
    e.page.fill("#id_cantidad", "27500")
    e.page.fill("#id_guia", "G-EV-01")
    e.page.fill("#id_fecha", (HOY + timedelta(days=3)).strftime("%Y-%m-%d"))
    e.clic("Registrar ingreso")
    e.captura("BUG-08", "Ingreso de cemento con fecha futura (dentro de 3 días)")


def bug12_fecha_url(e):
    s = e.ir("/produccion/programa-del-dia/?fecha=ma%C3%B1ana")
    e.captura("BUG-12", "Programa del día con la fecha escrita como texto (?fecha=mañana)", estado=s)


def bug13_cambio_72h(e):
    e.ir("/produccion/cambios/")
    e.page.select_option("#id_pista", label="Pista 1")
    e.page.select_option("#id_tipo", label="Cambio de máquina")
    fin = HOY - timedelta(hours=1)
    e.page.fill("#id_inicio", (fin - timedelta(hours=72)).strftime("%Y-%m-%dT%H:%M"))
    e.page.fill("#id_fin", fin.strftime("%Y-%m-%dT%H:%M"))
    e.clic("Registrar")
    e.captura("BUG-13", "Cambio de máquina cronometrado en 72 horas")


def bug14_despacho_texto(e):
    e.ir(f"/pedidos/{IDS['despacho']}/despachar/")
    e.page.evaluate("""() => { for (const i of document.querySelectorAll('input[name^=l_]')) {
        i.type = 'text'; i.removeAttribute('min'); i.removeAttribute('max'); } }""")
    e.page.fill("input[name^=l_]", "diez")
    e.clic("Registrar despacho")
    e.captura("BUG-14", "Despacho con la cantidad escrita como texto (validación del navegador desactivada)")


def bug11_nivel_servicio(e):
    e.ir("/catalogo/parametros/")
    fila = e.page.locator("tr", has=e.page.locator("code", has_text="nivel-servicio"))
    fila.locator("input").fill("1,5")
    e.clic("Guardar parámetros")
    e.captura("BUG-11a", "Parámetros: guardar el nivel de servicio = 1,5")
    s = e.ir("/inventario/materia-prima/")
    e.captura("BUG-11", "Materia prima después de fijar el nivel de servicio en 1,5", estado=s)


def bug15_inicio_consulta(e):
    e.ir("/")
    e.captura("BUG-15", "Inicio de Gerencia General (rol de solo lectura)")


BUGS = [("consulta", bug15_inicio_consulta), ("comercial", bug01_longitud_negativa), ("gerencia", bug03_orden_negativa), ("gerencia", bug04_tablero_anio),
        ("laboratorio", bug06_cierre_excede), ("laboratorio", bug07_ensayo_negativo), ("almacen", bug08_ingreso_futuro),
        ("pista", bug12_fecha_url), ("pista", bug13_cambio_72h), ("despacho", bug14_despacho_texto),
        ("admin", bug11_nivel_servicio)]


# ---------------------------------------------------------------------------
# Casos exitosos por historia de usuario (solo después de corregir)
# ---------------------------------------------------------------------------

def ok_hu21_login(e):
    e.ir("/cuentas/ingresar/")
    e.captura("HU21-a", "Pantalla de ingreso con los usuarios de prueba")


def ok_hu21_403(e):
    s = e.ir("/inventario/materia-prima/")
    e.captura("HU21-b", "Comercial intenta abrir Materia prima: acceso denegado (403)", estado=s)


def ok_hu01_pedido(e):
    e.ir("/pedidos/nuevo/")
    e.page.fill("#id_codigo", "SO990200")
    e.page.fill("#id_cliente_codigo", "CLI-0042")
    e.page.fill("#id_fecha_solicitada", (HOY + timedelta(days=15)).strftime("%Y-%m-%d"))
    e.page.select_option("#id_lineas-0-producto", label="LH 16/60")
    e.page.fill("#id_lineas-0-longitud_m", "4.33")
    e.page.fill("#id_lineas-0-cantidad", "40")
    e.page.select_option("#id_lineas-1-producto", label="VP2")
    e.page.fill("#id_lineas-1-longitud_m", "4.70")
    e.page.fill("#id_lineas-1-cantidad", "28")
    e.clic("Verificar capacidad")
    e.captura("HU02", "Promesa de entrega calculada con capacidad y stock", completa=True)
    e.clic("Guardar y comprometer")
    e.captura("HU01", "Pedido SO990200 registrado con su fecha comprometida")


def ok_hu01_validaciones(e):
    e.ir("/pedidos/nuevo/")
    e.page.fill("#id_codigo", "ABC123")
    e.page.fill("#id_cliente_codigo", "CLI-0042")
    e.page.fill("#id_fecha_solicitada", (HOY - timedelta(days=2)).strftime("%Y-%m-%d"))
    e.page.select_option("#id_lineas-0-producto", label="VP2")
    e.page.fill("#id_lineas-0-longitud_m", "5.00")
    e.page.fill("#id_lineas-0-cantidad", "28")
    e.clic("Verificar capacidad")
    e.captura("HU01-val", "Validaciones del pedido: formato SO, fecha solicitada y rango de longitud", completa=True)


def ok_hu03(e):
    e.ir("/pedidos/capacidad/")
    e.page.select_option("#id_producto", label="LH 16/60")
    e.page.fill("#id_longitud", "4.33")
    e.page.fill("#id_cantidad", "60")
    e.page.click("button:has-text('Calcular')")
    e.page.wait_for_load_state()
    e.captura("HU03", "Consulta de capacidad: ocupación de pistas y fecha factible", completa=True)


def ok_hu04(e):
    e.ir("/pedidos/?atrasados=1")
    e.captura("HU04", "Lista de pedidos filtrada por atrasados, con indicadores de cumplimiento")


def ok_hu05(e):
    e.ir("/produccion/programas/")
    e.clic("Calcular propuesta")
    e.captura("HU05-06", "Propuesta de programa: corte, secuencia EDD frente a agrupada y balance", completa=True)
    e.page.fill("input[name=nombre]", "Programa de prueba")
    e.clic("Guardar como borrador")
    e.clic("Aprobar programa")
    e.captura("HU07", "Programa aprobado por Gerencia")


def ok_hu16(e):
    e.ir("/produccion/programa-del-dia/")
    e.captura("HU16", "Programa del día con el patrón de corte de cada pista", completa=True)


def ok_hu10(e):
    e.ir(f"/produccion/corridas/{IDS['cierre']}/cerrar/")
    e.page.fill("#id_remanente_por_hilera", "59.4")
    e.clic("Cerrar corrida")
    e.captura("HU10", "Corrida cerrada: consumo de materia prima por lote y piezas al patio", completa=True)


def ok_hu11(e):
    e.ir(f"/produccion/corridas/{IDS['ensayo']}/")
    e.page.select_option("#id_edad", label="24 horas")
    e.page.fill("#id_resistencia_mpa", "24.5")
    e.clic("Registrar ensayo")
    e.captura("HU11", "Ensayo de 24 h registrado y evaluado contra la norma")
    e.ir("/produccion/ensayos/")
    e.captura("HU12", "Lista de ensayos con la marca «Bajo el mínimo»")


def ok_hu13(e):
    e.ir("/inventario/ingreso/")
    e.page.select_option("#id_insumo", label="Cemento (kg)")
    e.page.select_option("#id_proveedor", label="SOBOCE")
    e.page.fill("#id_cantidad", "27500")
    e.page.fill("#id_guia", "G-EV-02")
    e.clic("Registrar ingreso")
    e.captura("HU13", "Ingreso de cemento: lote nuevo y kárdex")


def ok_hu14(e):
    e.ir("/inventario/ajuste/")
    e.page.fill("#id_saldo_fisico", "-10")
    e.page.click("button[name=mp]")
    e.page.wait_for_load_state()
    e.captura("HU14", "Conteo físico: el navegador y el servidor rechazan un saldo negativo")


def ok_hu15(e):
    e.ir("/inventario/materia-prima/")
    e.captura("HU15", "Saldos, stock de seguridad y punto de reorden por insumo")
    e.ir("/inventario/abc-reorden/")
    e.captura("HU15-b", "Clasificación ABC y cálculo del ROP", completa=True)


def ok_hu08(e):
    e.ir("/inventario/ordenes-compra/")
    e.captura("HU08", "Órdenes de compra con el plazo real de reposición")


def ok_hu18(e):
    e.ir(f"/pedidos/{IDS['despacho']}/despachar/")
    e.clic("Registrar despacho")
    e.captura("HU18", "Despacho registrado: fecha real y descuento del patio")


def ok_hu09(e):
    e.ir("/reportes/tablero/?anio=2025")
    e.page.wait_for_timeout(800)
    e.captura("HU09", "Tablero de indicadores con el registro real de 2025", completa=True)


def ok_hu22(e):
    e.ir("/reportes/trazabilidad/?q=EV-CIERRE")
    e.captura("HU22", "Trazabilidad corrida → lotes de materia prima → ensayos")


def ok_hu23(e):
    e.ir("/reportes/")
    e.captura("HU23", "Índice de reportes PDF y Excel")


def ok_corte(e):
    e.ir("/produccion/corte/?ejemplo=p96")
    e.page.fill("#id_relleno", "2,50; 3,00; 3,50; 4,00")
    e.page.click("button:has-text('Optimizar')")
    e.page.wait_for_load_state()
    e.captura("ALG-corte", "Optimizador de corte con el pedido real P96 y relleno con stock", completa=True)


def ok_hu17(e):
    e.ir("/produccion/cambios/?anio=2025")
    e.page.select_option("#id_pista", label="Pista 1")
    e.page.select_option("#id_tipo", label="Cambio de máquina")
    fin = HOY - timedelta(hours=1)
    e.page.fill("#id_inicio", (fin - timedelta(minutes=95)).strftime("%Y-%m-%dT%H:%M"))
    e.page.fill("#id_fin", fin.strftime("%Y-%m-%dT%H:%M"))
    e.clic("Registrar")
    e.captura("HU17", "Cambio cronometrado (1,58 h) y cambios reales frente a mínimos de 2025", completa=True)


def ok_hu19(e):
    e.ir("/reportes/tablero/?anio=2025")
    e.captura("HU19", "Gerencia General: tablero en modo solo lectura")


def ok_hu20(e):
    e.ir("/cuentas/auditoria/")
    e.captura("HU20", "Registro de auditoría: quién hizo qué y cuándo")


EXITOSOS = [(None, ok_hu21_login), ("comercial", ok_hu21_403), ("comercial", ok_hu01_pedido), ("comercial", ok_hu01_validaciones),
            ("comercial", ok_hu03), ("comercial", ok_hu04), ("gerencia", ok_hu05), ("pista", ok_hu16), ("laboratorio", ok_hu10),
            ("laboratorio", ok_hu11), ("almacen", ok_hu13), ("almacen", ok_hu14), ("almacen", ok_hu15), ("gerencia", ok_hu08),
            ("despacho", ok_hu18), ("gerencia", ok_hu09), ("gerencia", ok_hu22), ("gerencia", ok_hu23), ("gerencia", ok_corte),
            ("pista", ok_hu17), ("consulta", ok_hu19), ("admin", ok_hu20)]

with sync_playwright() as p:
    navegador = p.chromium.launch()
    # Primero los defectos (sin el de parámetros), luego los casos exitosos y al final el de parámetros,
    # que deja el sistema con un valor inválido si el defecto existe.
    for usuario, f in BUGS[:-1]:
        escenario(navegador, usuario, f)
    if FASE == "despues":
        for usuario, f in EXITOSOS:
            escenario(navegador, usuario, f)
    escenario(navegador, *BUGS[-1])
    navegador.close()

(SALIDA / f"resultados_{FASE}.json").write_text(json.dumps(resultados, ensure_ascii=False, indent=1))
print(f"{len(resultados)} escenarios registrados en {SALIDA}")
for r in resultados:
    print(r["id"], "| EXCEPCIÓN" if "excepcion" in r else "", r.get("excepcion", "")[:120] or
          ("500" if r.get("error_servidor") else ""), "|", "; ".join(r.get("mensajes", []))[:110], "|", "; ".join(r.get("errores_formulario", []))[:110])
