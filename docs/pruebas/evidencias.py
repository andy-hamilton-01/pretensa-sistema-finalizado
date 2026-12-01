"""Pruebas de caja negra en el navegador y captura de evidencias (Playwright + Chromium).

Uso:  python docs/pruebas/evidencias.py <url_base> <ids.json> <carpeta_salida> <antes|despues>

- «antes»: ejecuta los escenarios de los defectos encontrados sobre el código sin corregir.
- «despues»: repite los mismos escenarios sobre el código corregido, los casos exitosos de cada historia y los
  escenarios del Capítulo V (versión 52).
Guarda una captura por escenario y un resultados_<fase>.json con lo que mostró el sistema. Cada captura lleva al pie
la fuente de los datos (de demostración, salvo que el escenario indique otra).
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
LEYENDA = "Datos de demostración generados por el sistema; no corresponden a resultados de la empresa."
REAL_2025 = "Registro de producción 2025 de la empresa (datos reales)."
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

    def captura(self, ident, titulo, completa=False, estado=None, fuente=LEYENDA):
        archivo = f"{FASE}_{ident}.png"
        self.page.evaluate("""([texto, completa]) => { const v = document.getElementById('leyenda-evidencia'); if (v) v.remove();
            const d = document.createElement('div'); d.id = 'leyenda-evidencia'; d.textContent = 'Fuente: ' + texto;
            d.style.cssText = (completa ? 'position:relative;' : 'position:fixed;left:0;right:0;bottom:0;') +
              'z-index:99999;background:#f4f6f8;color:#33414f;border-top:1px solid #9fb3c8;' +
              'font:12px Arial,sans-serif;padding:4px 10px;text-align:left';
            document.body.appendChild(d); }""", [fuente, completa])
        self.page.screenshot(path=str(SALIDA / archivo), full_page=completa)
        resultados.append({"id": ident, "titulo": titulo, "fase": FASE, "url": self.page.url.replace(BASE, ""),
                           "estado_http": estado, "captura": archivo, "fuente": fuente, **observar(self.page)})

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
    s = e.ir("/reportes/tablero/linea-base/?anio=dosmil" if FASE != "antes" else "/reportes/tablero/?anio=dosmil")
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


def tipo_de_cambio(e):
    if e.page.locator("#id_tipo_cambio").count():  # método estandarizado (Capítulo V): tipo y lista de verificación
        e.page.select_option("#id_tipo_cambio", label="Viguetera → extrusora")
        for campo in ("#id_pista_limpia", "#id_molde_correcto", "#id_ganchos_colocados", "#id_cargador_reservado"):
            e.page.check(campo)
    else:
        e.page.select_option("#id_tipo", label="Cambio de máquina")


def bug13_cambio_72h(e):
    e.ir("/produccion/cambios/")
    e.page.select_option("#id_pista", label="Pista 1")
    tipo_de_cambio(e)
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
    if e.page.locator("#id_resistencia_transferencia").count():
        e.page.fill("#id_resistencia_transferencia", "24.5")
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
    e.ir("/reportes/tablero/linea-base/?anio=2025")
    e.page.wait_for_timeout(800)
    e.captura("HU09", "Línea base 2025: diagnóstico con el registro real de 2025", completa=True, fuente=REAL_2025)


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
    e.ir("/produccion/cambios/?anio=2025&ventana=14")
    e.page.select_option("#id_pista", label="Pista 1")
    tipo_de_cambio(e)
    fin = HOY - timedelta(hours=1)
    e.page.fill("#id_inicio", (fin - timedelta(minutes=33)).strftime("%Y-%m-%dT%H:%M"))
    e.page.fill("#id_fin", fin.strftime("%Y-%m-%dT%H:%M"))
    e.clic("Registrar")
    e.captura("HU17", "Cambio registrado con el método estandarizado (33 min) y cambios de 2025 por ventana (Tabla 5.5)",
              completa=True, fuente="Cambios de 2025: registro de producción de la empresa; cambio registrado: dato de demostración.")


def ok_hu19(e):
    e.ir("/reportes/tablero/")
    e.page.wait_for_timeout(800)
    e.captura("HU19", "Gerencia General: tablero de los 13 indicadores en modo solo lectura")


def ok_hu20(e):
    e.ir("/cuentas/auditoria/")
    e.captura("HU20", "Registro de auditoría: quién hizo qué y cuándo")


# ---------------------------------------------------------------------------
# Capítulo V (versión 52)
# ---------------------------------------------------------------------------

def v52_fecha_aviso(e):
    e.ir("/pedidos/nuevo/")
    e.page.fill("#id_codigo", "SO990300")
    e.page.fill("#id_cliente_codigo", "CLI-0058")
    e.page.fill("#id_fecha_solicitada", (HOY + timedelta(days=1)).strftime("%Y-%m-%d"))
    e.page.select_option("#id_lineas-0-producto", label="LH 22/60")
    e.page.fill("#id_lineas-0-longitud_m", "6.40")
    e.page.fill("#id_lineas-0-cantidad", "30")
    e.clic("Verificar capacidad")
    e.captura("V52-01", "Regla 3 y 4: premoldeado solicitado para mañana; aviso «Informe la fecha al cliente antes de aceptar»",
              completa=True)


def v52_vigueta_reservada(e):
    e.ir("/pedidos/nuevo/")
    e.page.fill("#id_codigo", "SO990301")
    e.page.fill("#id_cliente_codigo", "CLI-0071")
    e.page.fill("#id_fecha_solicitada", (HOY + timedelta(days=2)).strftime("%Y-%m-%d"))
    e.page.select_option("#id_lineas-0-producto", label=IDS.get("vigueta_producto", "VP1"))
    e.page.fill("#id_lineas-0-longitud_m", IDS.get("vigueta_longitud", "3.00"))
    e.page.fill("#id_lineas-0-cantidad", "14")
    e.clic("Verificar capacidad")
    e.clic("Guardar y comprometer")
    e.captura("V52-02", "Regla 1: vigueta con existencia → día hábil siguiente y de Confirmado a Reservado (Cuadro 5.3)",
              completa=True)


def v52_cambio_sin_motivo(e):
    e.ir(f"/pedidos/{IDS['alerta']}/")
    e.page.fill("#id_fecha_nueva", (HOY + timedelta(days=6)).strftime("%Y-%m-%d"))
    e.page.evaluate("() => document.getElementById('id_motivo').removeAttribute('required')")  # se prueba el servidor
    e.clic("Registrar cambio")
    e.captura("V52-03", "Pedido con alerta de riesgo: el cambio de fecha sin motivo se rechaza", completa=True)


def v52_alertas(e):
    e.ir("/pedidos/alertas/")
    e.captura("V52-04", "Alertas de riesgo del día para el área comercial y cambios de fecha con su motivo")


def v52_pronostico(e):
    e.ir("/produccion/plan-maestro/?desde=2026-01")
    e.page.wait_for_timeout(800)
    e.captura("V52-05", "Pronóstico por descomposición (Tabla 5.2) y señal de rastreo fuera de ±4", completa=True,
              fuente="Ventas de 2025 y de septiembre de 2026: datos de la empresa (Tabla 3.9 y apartado 3.3.4); "
                     "el resto, datos de demostración.")


def v52_programa_maestro(e):
    e.ir("/produccion/plan-maestro/?desde=2026-01")
    e.page.click("button[data-bs-target='#t-pm']")
    e.page.wait_for_timeout(300)
    e.captura("V52-06", "Programa maestro de enero de 2026 a marzo de 2027 con la utilización de cada recurso (Tabla 5.3)",
              completa=True, fuente="Pronóstico con las ventas de 2025 de la empresa; capacidad parametrizada.")
    e.ir("/produccion/plan-maestro/?desde=2026-01&planta=1")
    e.page.click("button[data-bs-target='#t-pm']")
    e.page.wait_for_timeout(300)
    e.captura("V52-07", "Escenario de una corrida por día de planta: todos los meses quedan sin capacidad", completa=True,
              fuente="Pronóstico con las ventas de 2025 de la empresa; escenario de capacidad.")
    e.ir("/produccion/plan-maestro/?desde=2026-01")
    e.page.click("button[data-bs-target='#t-mat']")
    e.page.wait_for_timeout(300)
    e.captura("V52-08", "Requerimiento bruto de materiales de la vigueta (Tabla 5.4) y de los premoldeados por pedido",
              completa=True, fuente="Vigueta: pronóstico con las ventas de 2025; premoldeados: pedidos de demostración.")


def v52_materia_prima(e):
    e.ir("/inventario/materia-prima/")
    e.captura("V52-09", "Política de inventario por clase (Cuadro 5.2): punto de reorden, lote y cobertura")


def v52_cemento(e):
    e.ir("/inventario/materia-prima/")
    e.page.click("a:has-text('Cemento')")
    e.page.wait_for_load_state()
    e.captura("V52-10", "Cemento: plazo por tres puntos, SS = 1,65·d·σL, ROP, lote limitado por el almacén y sensibilidad (Tablas 5.11 y 5.12)",
              completa=True)


def v52_pt(e):
    e.ir("/inventario/producto-terminado/")
    e.captura("V52-11", "Vigueta: punto de reorden por longitud con el stock de seguridad de 20.100 ml repartido según las ventas")


def v52_regla(e):
    e.ir("/produccion/regla-de-combinacion/?ejemplo=130&anio=2025")
    e.page.fill("#id_remanente", "2.10")
    e.page.click("button:has-text('Aplicar la regla')")
    e.page.wait_for_load_state()
    e.captura("V52-12", "Regla de combinación aplicada a la corrida n.º 130 (Tabla 5.8) y simulación sobre el registro 2025",
              completa=True, fuente=REAL_2025)


def v52_checklist(e):
    e.ir("/produccion/cambios/?anio=2025&ventana=14")
    e.page.select_option("#id_pista", label="Pista 2")
    e.page.select_option("#id_tipo_cambio", label="Extrusora → viguetera")
    fin = HOY - timedelta(hours=2)
    e.page.fill("#id_inicio", (fin - timedelta(minutes=26)).strftime("%Y-%m-%dT%H:%M"))
    e.page.fill("#id_fin", fin.strftime("%Y-%m-%dT%H:%M"))
    e.page.check("#id_pista_limpia")
    e.clic("Registrar")
    e.captura("V52-13", "Cambio sin la lista de verificación completa: se rechaza (método estandarizado)", completa=True,
              fuente="Cambios de 2025: registro de producción de la empresa; cambio intentado: dato de demostración.")


def v52_aviso(e):
    e.ir("/produccion/programa-del-dia/")
    e.captura("V52-14", "Programa del día: aviso del cambio de mañana con la reserva del cargador")


def v52_tablero(e):
    e.ir("/reportes/tablero/")
    e.page.wait_for_timeout(900)
    e.captura("V52-15", "Tablero de los 13 indicadores (Tabla 5.14) con semáforo y evolución de 12 meses", completa=True)


def v52_tablero_area(e):
    e.ir("/reportes/tablero/")
    e.page.wait_for_timeout(900)
    e.captura("V52-16", "Área comercial: ve solo sus indicadores (cumplimiento y fecha comprometida)")


V52 = [("comercial", v52_fecha_aviso), ("comercial", v52_vigueta_reservada), ("comercial", v52_cambio_sin_motivo),
       ("comercial", v52_alertas), ("gerencia", v52_pronostico), ("gerencia", v52_programa_maestro),
       ("almacen", v52_materia_prima), ("gerencia", v52_cemento), ("comercial", v52_pt), ("gerencia", v52_regla),
       ("pista", v52_checklist), ("pista", v52_aviso), ("gerencia", v52_tablero), ("comercial", v52_tablero_area)]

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
        for usuario, f in V52 + EXITOSOS:
            escenario(navegador, usuario, f)
    escenario(navegador, *BUGS[-1])
    navegador.close()

(SALIDA / f"resultados_{FASE}.json").write_text(json.dumps(resultados, ensure_ascii=False, indent=1))
print(f"{len(resultados)} escenarios registrados en {SALIDA}")
for r in resultados:
    print(r["id"], "| EXCEPCIÓN" if "excepcion" in r else "", r.get("excepcion", "")[:120] or
          ("500" if r.get("error_servidor") else ""), "|", "; ".join(r.get("mensajes", []))[:110], "|", "; ".join(r.get("errores_formulario", []))[:110])
