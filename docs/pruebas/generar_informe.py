"""Genera el Informe del Plan y Matriz de Ejecución de Pruebas de Software (HTML → PDF con Chromium).

Uso:  python docs/pruebas/generar_informe.py
Lee:  resultados_pruebas_antes.json (ciclo 1, código original, 17/11), resultados_pruebas.json (ciclo 2, código
      corregido, 17/11), resultados_pruebas_v52.json (ciclo 3, alineación con el Capítulo V versión 52, 30/11),
      evidencias/resultados_*.json y capturas, cobertura.json (ciclo 3).
"""
import html
import json
from collections import Counter, defaultdict
from pathlib import Path

from playwright.sync_api import sync_playwright

AQUI = Path(__file__).resolve().parent
C1 = json.loads((AQUI / "resultados_pruebas_antes.json").read_text())
C2 = json.loads((AQUI / "resultados_pruebas.json").read_text())
C3 = json.loads((AQUI / "resultados_pruebas_v52.json").read_text())
LEYENDA = "Datos de demostración generados por el sistema; no corresponden a resultados de la empresa."
EV = {f: {r["id"]: r for r in json.loads((AQUI / "evidencias" / f"resultados_{f}.json").read_text())} for f in ("antes", "despues")}
COB = json.loads((AQUI / "cobertura.json").read_text())
e = html.escape

HU = {
    "HU-01": "Registrar el pedido confirmado en Odoo (código SO)", "HU-02": "Promesa de entrega con capacidad y existencias",
    "HU-03": "Consultar ocupación de pistas y saldo de viguetas", "HU-04": "Ciclo de estados del pedido y atrasados",
    "HU-05": "Programa de producción y combinación de longitudes", "HU-06": "Comparar EDD frente a agrupamiento",
    "HU-07": "Aprobar el programa", "HU-08": "Órdenes de compra y plazo de reposición",
    "HU-09": "Línea base 2025 (diagnóstico)", "HU-10": "Registrar el corte y cerrar la corrida",
    "HU-11": "Registrar ensayos de resistencia", "HU-12": "Marcar ensayos bajo la norma",
    "HU-13": "Ingreso de materia prima por lote", "HU-14": "Conteo físico y ajuste",
    "HU-15": "Punto de reorden, ABC y alertas", "HU-16": "Programa del día con patrón de corte",
    "HU-17": "Inicio y fin del vaciado; registro de cambios", "HU-18": "Registrar el despacho de un pedido reservado",
    "HU-19": "Consulta de solo lectura (Gerencia General)", "HU-20": "Administración, parámetros y auditoría",
    "HU-21": "Ingreso al sistema y menú por rol", "HU-22": "Trazabilidad pedido → corrida → lote → ensayo",
    "HU-23": "Reportes PDF y Excel",
    "HU-24": "Alertas de riesgo y cambios de fecha con motivo", "HU-25": "Pronóstico de la vigueta y señal de rastreo",
    "HU-26": "Programa maestro, capacidad parametrizada y materiales", "HU-27": "Secuenciación quincenal",
    "HU-28": "Cambio estandarizado: aviso y lista de verificación", "HU-29": "Regla de combinación de longitudes",
    "HU-30": "Inventario por tres puntos, lote y punto de reorden por longitud", "HU-31": "Tablero de 13 indicadores",
    "ALG": "Precisión de los algoritmos (oráculos y pruebas aleatorias)",
    "REAL": "Datos reales: registro de producción 2025", "E2E": "Flujo completo de punta a punta",
}

# Pruebas del Sprint 4 (anteriores a esta matriz): se clasifican con la misma ficha
REG = {
    "test_roles.RolesTest.test_anonimo_va_al_login": ("HU-21", "Validación de entrada", "Caja negra", "Acceso sin sesión", "Abrir /pedidos/ sin ingresar", "Redirige a la pantalla de ingreso"),
    "test_roles.RolesTest.test_permitido_y_prohibido_por_rol": ("HU-21", "Validación de entrada", "Caja negra", "URL permitida y prohibida para cada rol", "7 roles × 1 URL propia y 1 ajena", "200 en la propia; 403 en la ajena"),
    "test_roles.RolesTest.test_menu_filtrado": ("HU-21", "Comportamiento de la interfaz", "Caja negra", "Menú filtrado por rol", "Ingreso como almacén y como comercial", "Cada rol ve solo sus opciones"),
    "test_roles.RolesTest.test_administrador_ve_todo": ("HU-20", "Comportamiento de la interfaz", "Caja negra", "Administrador accede a todo", "4 pantallas de distintos roles", "200 en todas"),
    "test_roles.RolesTest.test_auditoria_registra_usuario": ("HU-20", "Integridad de datos", "Integración", "Auditoría de un pedido creado", "Comercial registra SO900001", "Auditoría con usuario, acción y registro"),
    "test_pedidos.PedidosTest.test_promesa_respeta_capacidad_de_pistas": ("HU-02", "Precisión del algoritmo", "Integración", "Fecha comprometida con pistas 1–3 ocupadas 3 días hábiles", "Losa de 1 corrida, materia prima cubierta", "Libre: vaciado + 3 días hábiles; ocupada: 3 días hábiles más tarde"),
    "test_pedidos.PedidosTest.test_promesa_respeta_capacidad_de_la_maquina": ("HU-02", "Precisión del algoritmo", "Integración", "Fecha con la extrusora limitada por parámetro", "3 corridas; extrusora 2 por día (CapacidadPlanta)", "La 3.ª corrida pasa al día hábil siguiente"),
    "test_pedidos.PedidosTest.test_vigueta_con_stock_se_promete_en_24_h": ("HU-02", "Precisión del algoritmo", "Integración", "Vigueta con y sin saldo", "140 en patio; pedidos de 100 y de 200", "100 → día hábil siguiente, de existencia; 200 → producción"),
    "test_pedidos.PedidosTest.test_pedidos_comprometidos_reservan_capacidad": ("HU-02", "Precisión del algoritmo", "Integración", "Reserva de capacidad entre pedidos", "3 pedidos de 1 corrida; extrusora 2 por día", "Vaciados 1, 1 y 2 → +3, +3 y +4 días hábiles"),
    "test_pedidos.PedidosTest.test_atrasado_si_se_despacha_despues_de_lo_comprometido": ("HU-04", "Precisión del algoritmo", "Integración", "Marca de atraso al despachar", "Despacho 2 días tarde", "Atrasado, 2 días"),
    "test_pedidos.PedidosTest.test_a_tiempo": ("HU-04", "Precisión del algoritmo", "Integración", "Despacho a tiempo", "Despacho 1 día antes de lo comprometido", "No atrasado; cumplió lo comprometido"),
    "test_pedidos.PedidosTest.test_estados_del_pedido": ("HU-04", "Integridad de datos", "Integración", "Ciclo de estados del pedido", "Programar → iniciar → cerrar con ensayo → reservar → despachar", "Confirmado → Programado → En producción → En patio → Reservado → Despachado, con historial"),
    "test_inventario.InventarioTest.test_cerrar_corrida_descuenta_segun_dosificacion": ("HU-10", "Precisión del algoritmo", "Integración", "Consumo por dosificación al cerrar", "VP2, 14 × 165 m = 16,17 m³", "Cemento 5.772,69 kg; arena 14,07 m³; grava 8,89 m³; acero 1.335,18 kg"),
    "test_inventario.InventarioTest.test_sin_saldo_no_se_cierra_ni_queda_negativo": ("HU-10", "Integridad de datos", "Integración", "Cierre sin saldo de cemento", "Cemento 1.000 kg (se necesitan 5.773)", "Se rechaza y no se guarda nada"),
    "test_inventario.InventarioTest.test_ajuste_por_conteo_es_la_unica_correccion": ("HU-14", "Integridad de datos", "Unitaria", "Ajustes por conteo", "1.000 → 800 → 1.200; −5", "Saldos exactos; −5 rechazado"),
    "test_inventario.InventarioTest.test_consumo_fifo_por_lote": ("HU-13", "Precisión del algoritmo", "Unitaria", "Consumo FIFO de dos lotes", "Lotes de 1.000 y 1.000; consumo 1.500", "Saldos 0 y 500"),
    "test_inventario.InventarioTest.test_despacho_descuenta_producto_terminado": ("HU-18", "Integridad de datos", "Integración", "Despacho descuenta el patio", "Pedido reservado: 150 de 200 piezas; luego 80 sin saldo", "Saldo 50; el segundo se rechaza"),
    "test_inventario.InventarioTest.test_stock_de_emergencia_y_punto_de_reorden": ("HU-15", "Precisión del algoritmo", "Unitaria", "Stock de emergencia (referencia) y punto de reorden por longitud", "4,0 / 6,0 / 3,0 m; 126 piezas de 4,30 m, única longitud vendida", "140 / 70 / 0; ROP ≥ 20.100 / 4,30; alerta"),
    "test_inventario.InventarioTest.test_abc_reproduce_tabla_4_5": ("HU-15", "Precisión del algoritmo", "Integración", "ABC con los consumos de 2025", "Tabla 4.5 del proyecto", "CEM A, ACE A (84,5 %), ARE B, GRA C, ADI C"),
    "test_reorden.ReordenFormulaTest.test_plazo_constante": ("HU-15", "Precisión del algoritmo", "Unitaria", "ROP con plazo constante", "d̄ 11.000, σd 2.000, L 4, 95 %", "SS 6.579,4; ROP 50.579,4"),
    "test_reorden.ReordenFormulaTest.test_plazo_variable": ("HU-15", "Precisión del algoritmo", "Unitaria", "ROP con plazo variable", "Plazos 2, 4, 6; 90 %", "SS = z·√(L·σd² + d̄²·σL²)"),
    "test_reorden.ReordenSistemaTest.test_plazo_sale_de_las_ordenes_de_compra": ("HU-08", "Precisión del algoritmo", "Integración", "Plazo L desde órdenes de compra", "Órdenes de 2 y 4 días", "L = 3 días"),
    "test_corte.CorteTest.test_p96_no_peor_que_ffd_y_nunca_negativo": ("HU-05", "Precisión del algoritmo", "Unitaria", "Corte del pedido real P96", "LH 16/60, 63 piezas, pista 165 m", "1 corrida; remanente ≤ FFD y ≥ mínimo; 272,88 ml"),
    "test_corte.CorteTest.test_relleno_reduce_el_remanente": ("HU-05", "Precisión del algoritmo", "Unitaria", "Relleno con stock en P96", "Relleno 2,50 / 3,00 / 3,50 / 4,00 m", "Evitable < 0,5 m"),
    "test_corte.CorteTest.test_varias_corridas_optimo_no_peor_que_ffd": ("HU-05", "Precisión del algoritmo", "Unitaria", "Óptimo frente a FFD en varias corridas", "5 demandas aleatorias de vigueta", "Corridas y remanente ≤ FFD"),
    "test_corte.CorteTest.test_caso_donde_gilmore_gomory_gana": ("HU-05", "Precisión del algoritmo", "Unitaria", "Caso donde el óptimo supera a FFD", "2 × 4 y 4 × 3 en barra de 10", "FFD 3 corridas; óptimo 2"),
    "test_corte.CorteTest.test_pieza_mas_larga_que_la_hilera": ("HU-05", "Validación de entrada", "Unitaria", "Pieza más larga que la hilera", "Pieza de 170 m", "ValueError"),
    "test_corte.CorteTest.test_heuristica_sin_solver": ("HU-05", "Precisión del algoritmo", "Unitaria", "Respaldo heurístico BFD", "P96 con método BFD", "1 corrida"),
    "test_cambios.CambiosEjemploTest.test_secuencia_de_ejemplo": ("HU-09", "Precisión del algoritmo", "Unitaria", "Cambios reales y mínimos de ejemplo", "Pista 1: V E V E | E V", "4 reales / 2 mínimos; molde 3"),
    "test_cambios.CambiosEjemploTest.test_minimo_por_programacion_dinamica": ("HU-09", "Precisión del algoritmo", "Unitaria", "Mínimo por programación dinámica", "{A,B}, {B,C}", "2 cambios"),
    "test_cambios.CambiosEjemploTest.test_secuenciacion_agrupa_sin_atrasar": ("HU-06", "Precisión del algoritmo", "Unitaria", "Agrupamiento sin atraso", "A B A B con holgura", "EDD 3 cambios; agrupado 1; 0 atrasadas"),
    "test_cambios.CambiosSistemaTest.test_cambios_desde_corridas_registradas": ("HU-09", "Precisión del algoritmo", "Integración", "Cambios desde corridas registradas", "VP1, LH16, VP1 en pista 1; LH10 en pista 2", "2 de máquina; 1 de molde"),
    "test_cambios.AceptacionExcel2025Test.test_reproduce_el_registro_2025": ("REAL", "Precisión del algoritmo", "Integración", "Prueba de aceptación con el Excel 2025", "468 registros reales", "455 corridas; 834.887,7 ml; 1,34 %; 83/33 y 76/32; 97 h; 2.137,7 m evitables"),
    "test_flujo.FlujoCompletoTest.test_de_la_confirmacion_al_despacho": ("E2E", "Integridad de datos", "Integración", "De la confirmación al despacho (6 roles)", "SO131841 con las líneas de P96", "Programado → cerrado con ensayo → En patio → Reservado → despachado a tiempo → trazabilidad PDF"),
}

# Pruebas renombradas entre ciclos (clave actual → clave anterior)
ALIAS = {"test_inventario.InventarioTest.test_stock_de_emergencia_y_punto_de_reorden": "test_inventario.InventarioTest.test_stock_de_emergencia",
         "CP-REAL-05": "CP-REAL-05"}

# Defectos encontrados: caso(s) que los detectan
BUGS = [
    ("BUG-01", "HU-01", "Alta", "Se aceptaban líneas con longitud ≤ 0 o mayor que la pista en productos sin rango (LAM, PMR1); el sistema calculaba una fecha para piezas imposibles.",
     "La validación solo comparaba con el rango del producto, que no existe para placas y postes.", "Función validar_longitud(): longitud > 0, dentro del rango y menor que la longitud útil máxima de las pistas (pedidos/forms.py).", ["CP-HU01-06", "CP-HU01-07"]),
    ("BUG-02", "HU-03", "Media", "La consulta rápida de capacidad calculaba fechas para longitudes fuera del rango del producto (VP2 de 6,00 m).",
     "El formulario de consulta no tenía validación cruzada producto–longitud.", "ConsultaCapacidadForm.clean() usa validar_longitud().", ["CP-HU03-03"]),
    ("BUG-03", "HU-08", "Media", "Se registraban órdenes de compra con cantidad 0 o negativa y con fecha de pedido futura, lo que falsea el plazo de reposición.",
     "El modelo no restringía el signo ni la fecha.", "OrdenCompraForm.clean_cantidad() y clean_fecha_pedido() (inventario/forms.py).", ["CP-HU08-02", "CP-HU08-04"]),
    ("BUG-04", "HU-09 / HU-17", "Alta", "Un año escrito como texto en la dirección (?anio=dosmil) producía un error 500 en el tablero y en la pantalla de cambios.",
     "int() sin control de excepción sobre un parámetro de la URL.", "Función def_entero() con valor por defecto (reportes/views.py, produccion/views.py).", ["CP-HU09-03", "CP-HU17-06"]),
    ("BUG-05", "HU-10", "Media", "Una cantidad cortada escrita como texto mostraba al laboratorio el mensaje técnico en inglés «invalid literal for int()».",
     "Conversión int() directa del valor enviado.", "Función entero_no_negativo() con mensaje en español (catalogo/models.py).", ["CP-HU10-04"]),
    ("BUG-06", "HU-10", "Crítica", "El cierre aceptaba piezas + remanente mayores que la longitud de la pista (175,6 m por hilera en una pista de 165 m), lo que falsea el consumo y el remanente.",
     "No se verificaba la consistencia física del corte.", "cerrar_corrida() compara por hilera (piezas + remanente + observado) / hileras con la pista y rechaza el cierre si la excede en más de 0,01 m (produccion/servicios.py).", ["CP-HU10-05", "CP-HU10-08"]),
    ("BUG-07", "HU-11", "Alta", "Se registraban ensayos con resistencia ≤ 0 o > 100 MPa y con fecha anterior al vaciado; un ensayo de −5 MPa quedaba como «bajo el mínimo».",
     "El formulario no tenía rango físico ni relación con la fecha de la corrida.", "EnsayoForm valida 0 < MPa ≤ 100 y fecha entre el vaciado y hoy (produccion/forms.py).", ["CP-HU11-02", "CP-HU11-03"]),
    ("BUG-08", "HU-13", "Media", "Se podía registrar el ingreso de material con fecha futura.",
     "Sin control de fecha en el ingreso.", "IngresoForm.clean() rechaza fechas futuras (inventario/forms.py).", ["CP-HU13-05"]),
    ("BUG-09", "HU-14", "Media", "El conteo de producto terminado creaba existencias con longitud negativa o fuera del rango del producto.",
     "Sin validación cruzada producto–longitud en el ajuste.", "AjustePTForm.clean() usa validar_longitud().", ["CP-HU14-03"]),
    ("BUG-10", "HU-15", "Crítica", "Error de precisión: el consumo diario incluía el día en curso, que a media jornada tiene poco o ningún consumo. Con 4 días de 9.000 / 13.000 kg el sistema calculaba d̄ = 8.800 kg y SS = 11.048,7 kg en lugar de d̄ = 11.000 kg y SS = 4.652,35 kg (+137 %).",
     "La serie de consumo terminaba hoy en vez de ayer.", "consumos_diarios() usa solo días completos (inventario/servicios.py).", ["CP-HU15-02"]),
    ("BUG-11", "HU-15 / HU-20", "Crítica", "Los parámetros no tenían rango: un nivel de servicio de 1,5 se guardaba y dejaba fuera de servicio (error 500) Materia prima, ABC, el tablero y el inicio de Almacén; también se aceptaban tiempos negativos.",
     "La pantalla de parámetros solo comprobaba que el valor fuera numérico.", "Parametro.clean() con el rango de cada parámetro y full_clean() antes de guardar; también aplica en /admin (catalogo/models.py y views.py).", ["CP-HU15-04", "CP-HU20-02"]),
    ("BUG-12", "HU-16", "Alta", "Una fecha mal escrita en la dirección del programa del día (?fecha=mañana) producía un error 500.",
     "fromisoformat() sin control de excepción.", "Función def_fecha(): si la fecha no es válida se muestra hoy.", ["CP-HU16-02"]),
    ("BUG-13", "HU-17", "Media", "Se aceptaban cambios de máquina cronometrados en 72 h, que distorsionan el tiempo estándar.",
     "Sin límite superior de duración.", "EventoCambioForm rechaza duraciones mayores de 24 h.", ["CP-HU17-04"]),
    ("BUG-14", "HU-18", "Alta", "El despacho mostraba «invalid literal for int()» ante texto y aceptaba fechas futuras o anteriores a la confirmación del pedido, lo que falsea el indicador de cumplimiento.",
     "Conversión int() directa y fecha sin validar.", "registrar_despacho() valida cantidades y fecha (pedidos/servicios.py y views.py).", ["CP-HU18-03", "CP-HU18-06", "CP-HU18-07"]),
    ("BUG-15", "HU-19", "Media", "Gerencia General veía en su inicio «Su usuario no tiene un rol asignado», y un usuario realmente sin rol recibía 403 en su propio inicio, sin explicación. Se detectó en la prueba de caja negra en el navegador.",
     "La pantalla de inicio exigía uno de los roles y el aviso dependía de que no hubiera tarjetas.", "Inicio con @login_required, tarjetas de solo lectura para Gerencia General y aviso solo si el usuario no tiene grupo (reportes/views.py, inicio.html).", ["CP-HU19-02", "CP-HU19-03"]),
    ("BUG-16", "HU-20", "Media", "Ciclo 3: con los parámetros del Capítulo V de mil o más (2.272,75 ml por corrida, 20.100 ml de stock de seguridad, año base 2025), la pantalla los mostraba con separador de miles y, al guardar, rechazaba «Valor inválido para anio-base-pronostico» y «ml-por-corrida-vigueta». Se detectó en la prueba en el navegador.",
     "El valor se mostraba localizado (2.272,75) y el servidor solo cambiaba la coma por punto.", "La pantalla muestra el valor sin formato regional y el servidor acepta «2.272,75», «20.500» y «2272.75» (catalogo/views.py, parametros.html).", ["CP-HU20-06"]),
]
CP_BUG = {cp: b[0] for b in BUGS for cp in b[6]}

DEFECTOS_PRUEBA = [
    ("TD-01", "CP-REAL-03", "El caso esperaba 834.887,70 ml y 11.300,90 m; el sistema da 834.887,73 y 11.300,92. El diagnóstico publica las cifras con un decimal, por lo que el sistema era correcto.", "Se compara redondeando a un decimal."),
    ("TD-02", "CP-REAL-04", "Se supuso que habría más de 300 corridas reales evaluables; son 220 (de un solo producto, con piezas múltiplo de las hileras y sobre el mínimo técnico). Las 220 pasaron.", "Se fija el número real: 220."),
    ("TD-03", "CP-HU15-02", "Tras corregir BUG-10 el sistema dio SS = 4.652,35 kg; el valor esperado (4.652,4) se había calculado a mano con z redondeado a 1,6449.", "Valor esperado exacto con z = 1,644854: 4.652,35 kg."),
    ("TD-04", "CP-REAL-05", "El hallazgo inicial de 153 registros inconsistentes era un error del caso: sumaba dos veces los metros recuperados del producto observado (columnas 57 y 58) y comparaba el total con hileras × la longitud calculada. Comparado por hilera con la pista nominal (columna 60) y una tolerancia de 0,01 m, quedan 439 exactos, 1 que excede (n.º 88, +0,375 m) y 28 que no llegan, 26 de ellos en pistas combinadas; el n.º 342 tiene el total de metros escrito a mano como 1.", "Comparación por hilera con tolerancia de 0,01 m; el importador usa la pista nominal y el observado no recuperado (columna 55)."),
    ("TD-05", "CP-HU30-01 a 04", "Las Tablas 5.11 y 5.12 publican valores redondeados al kilogramo calculados con la demanda diaria redondeada (8.845 kg); el sistema, con 8.845,16 kg, da 9.729,7 y 24.471,6 kg.", "Se compara con una tolerancia de ±1 kg."),
    ("TD-06", "CP-HU29-02", "Cerrado. La Tabla 5.9 se reproduce con los criterios del sistema y la diferencia con el documento es menor a un punto. Tiene dos causas: (1) el tope anual del 5 % por longitud se aplica de otra forma: el sistema lo acumula en el orden cronológico de las corridas sobre la producción de 2025 de cada longitud y descuenta tanto la longitud que se acorta como la que se alarga; (2) la medida estándar de los premoldeados se define de otra forma: el sistema considera estándar las medidas del mismo producto con demanda en el mes.", "Se documentan las dos causas; el caso verifica los órdenes de magnitud sobre todas las corridas de 2025 y la pantalla de la regla acepta la lista de la muestra."),
    ("TD-07", "CP-HU29-05", "Se esperaba agregar una pieza de 4,30 m en un sobrante de 4,20 m; con el corte de 1,5 cm no cabe y el sistema agregó correctamente la de 3,10 m.", "Valor esperado corregido."),
]

# Casos de regresión cuyo resultado esperado cambió por el Capítulo V (versión 52): no son defectos
CAMBIOS_V52 = [
    ("Ciclo de estados del Cuadro 5.3 (En patio y Reservado; solo se despacha lo reservado)", "CP-HU04-01 a 03, CP-HU18-01 a 08, CP-REG de HU-04 y HU-18, E2E"),
    ("Fecha comprometida en días hábiles: vaciado + 1 día de curado y corte + 2 de margen; materia prima cubierta", "CP-HU02-01, CP-HU02-02, CP-HU03-02, CP-REG de HU-02"),
    ("Mínimos técnicos de la Tabla 4.3 (1,70; 3,75; 1,70; 5,67 y 6,50 m)", "CP-HU05-06, CP-HU09-01, CP-HU10-07, CP-REAL-03 (2.548,5 → 2.137,7 m), CP-REAL-04 (220 → 218), CP-REG de REAL"),
    ("Capacidad por máquina como parámetro (tres corridas diarias, Tabla 5.3)", "CP-REG de HU-02 (la prueba fija dos por día para la extrusora)"),
    ("Punto de reorden por longitud en lugar del stock de emergencia", "CP-HU05-07, CP-REG de HU-15"),
    ("Ensayo de transferencia también para los premoldeados", "CP-HU12-02"),
    ("Cambio con el método estandarizado: tipo de cambio y lista de verificación", "CP-HU17-01 a 04"),
    ("Tablero de gestión y pestaña Línea base 2025", "CP-HU09-02, CP-HU09-03, CP-REG de HU-21"),
    ("Tres reglas de secuenciación (EDD, agrupada y quincenal)", "CP-ALG-07"),
]

ORACULOS = [
    ("Tabla 5.1", "Promedio móvil de dos meses: MAD 10.799 ml, error 18,7 %, señal 0,28; RMSE 12.180 → SS ≈ 20.100 ml", "CP-HU25-02"),
    ("Tabla 5.2", "Índices y pronóstico: nivel 63.965 ml; enero 1,244 → 79.602 ml; total 2026 767.583 ml; error de ajuste 10,3 %", "CP-HU25-01"),
    ("Apartado 5.2.1.1 a", "Septiembre de 2026 (18.200 ml): error −33.246 ml, señal −4,09 fuera de ±4 y aviso", "CP-HU25-03"),
    ("Tabla 5.3", "Programa maestro: 15 meses, 444 corridas, 390 días; 37,9 / 14,1 / 22,3 %", "CP-HU26-01"),
    ("Tabla 5.4", "Materiales: 7.415 m³, 2.647,1 t de cemento, 6.451 m³ de arena, 4.078 de grava, 583,3 t de acero", "CP-HU26-02"),
    ("Tabla 5.5", "Cambios: actual 83/76; semanal 67/59; quincenal 55/47; mensual 33/32; espera 6, 12 y 26 días", "CP-HU27-01"),
    ("Tabla 5.8", "Corrida n.º 130: alargar 4,80 → 5,20 m; remanente 2,10 → 1,70 m; 5,60 m recuperados", "CP-HU29-01, CP-HU29-04"),
    ("Tabla 5.9", "Regla sobre todas las corridas de 2025: vigueta 96,6 % del evitable (tabla 99,1 %); total 82,5 % (83,8 %)", "CP-HU29-02"),
    ("Tabla 5.11", "Cemento: SS 9.729, ROP 24.471, máximo 37.389 kg; acero: 1.572, 3.953 y 8.639 kg; EOQ 43.734 y 7.067", "CP-HU30-01, 02, 04"),
    ("Tabla 5.12", "Sensibilidad m = 1, 2, 3: cemento 24.471 / 30.368 / 36.265; acero 3.953 / 4.906 / 5.859 kg", "CP-HU30-03"),
]


def ficha(r):
    """Ficha del caso: id, HU, categoría, tipo, título, entrada, esperado."""
    clave = r["prueba"].replace("tests.", "")
    if r["doc"].startswith("CP-"):
        lineas = [l.strip() for l in r["doc"].splitlines() if l.strip()]
        cp, cat, tipo = [x.strip() for x in lineas[0].split("|")]
        entrada = next((l[8:].strip() for l in lineas if l.startswith("Entrada:")), "")
        esperado = next((l[9:].strip() for l in lineas if l.startswith("Esperado:")), "")
        partes = cp.split("-")
        hu = f"HU-{partes[1][2:]}" if partes[1].startswith("HU") else partes[1]
        return {"cp": cp, "hu": hu, "cat": cat, "tipo": tipo, "titulo": lineas[1], "entrada": entrada, "esperado": esperado}
    hu, cat, tipo, titulo, entrada, esperado = REG[clave]
    return {"cp": None, "hu": hu, "cat": cat, "tipo": tipo, "titulo": titulo, "entrada": entrada, "esperado": esperado, "clave": clave}


def clave_ciclo(r):
    doc = r["doc"]
    if doc.startswith("CP-"):
        return doc.split("|")[0].strip()
    return r["prueba"].replace("tests.", "")


ciclo1 = {clave_ciclo(r): r for r in C1}
ciclo2 = {clave_ciclo(r): r for r in C2}
casos = []
for r in C3:
    f = ficha(r)
    k = clave_ciclo(r)
    previa = ALIAS.get(k, k)
    f["c1"] = ciclo1[previa]["estado"] if previa in ciclo1 else None
    f["c2"] = ciclo2[previa]["estado"] if previa in ciclo2 else None
    f["c3"] = r["estado"]
    f["seg"] = r["segundos"]
    casos.append(f)
# Numeración de los casos del Sprint 4
n = 0
for f in sorted((c for c in casos if not c["cp"]), key=lambda c: (c["hu"], c["clave"])):
    n += 1
    f["cp"] = f"CP-REG-{n:02d}"

ORDEN = [f"HU-{i:02d}" for i in range(1, 32)] + ["ALG", "REAL", "E2E"]
por_hu = defaultdict(list)
for c in casos:
    por_hu[c["hu"]].append(c)
for lista in por_hu.values():
    lista.sort(key=lambda c: (c["cp"].startswith("CP-REG"), c["cp"]))

CAT = {"Validación de entrada": "VE", "Precisión del algoritmo": "PA", "Comportamiento de la interfaz": "CI", "Integridad de datos": "ID"}
TIPO = {"Unitaria": "U", "Integración": "I", "Caja negra": "CN"}
total = len(casos)
en_c1 = [c for c in casos if c["c1"] is not None]
en_c2 = [c for c in casos if c["c2"] is not None]
c1_ok = sum(1 for c in en_c1 if c["c1"] == "ok")
c2_ok = sum(1 for c in en_c2 if c["c2"] == "ok")
c3_ok = sum(1 for c in casos if c["c3"] == "ok")
nuevos_v52 = total - len(en_c2)

# ---------------------------------------------------------------------------
# Evidencias (figuras)
# ---------------------------------------------------------------------------
figuras, fig_de = [], {}


def nueva_figura(clave, titulo):
    figuras.append(clave)
    fig_de[clave] = len(figuras)
    return len(figuras)


for b in BUGS:
    nueva_figura(b[0], b[0])  # con captura o, si no la hay, con la salida de la prueba automatizada
EXITO = [k for k in EV["despues"] if not k.startswith("BUG") and not k.startswith("V52")]
for k in EXITO:
    nueva_figura(k, k)
V52 = [k for k in EV["despues"] if k.startswith("V52")]
for k in V52:
    nueva_figura(k, k)
HU_V52 = {"V52-01": ["HU-02"], "V52-02": ["HU-02", "HU-04"], "V52-03": ["HU-24"], "V52-04": ["HU-24"], "V52-05": ["HU-25"],
          "V52-06": ["HU-26"], "V52-07": ["HU-26"], "V52-08": ["HU-26"], "V52-09": ["HU-30"], "V52-10": ["HU-30"],
          "V52-11": ["HU-30"], "V52-12": ["HU-29"], "V52-13": ["HU-28"], "V52-14": ["HU-28"], "V52-15": ["HU-31"],
          "V52-16": ["HU-31"]}

EVID_HU = defaultdict(list)
for b in BUGS:
    for h in b[1].split(" / "):
        EVID_HU[h].append(fig_de[b[0]])
for k in EXITO:
    h = {"ALG-corte": "HU-05", "HU05-06": "HU-05"}.get(k, "HU-" + k[2:4])
    EVID_HU[h].append(fig_de[k])
    if k == "HU05-06":
        EVID_HU["HU-06"].append(fig_de[k])
        EVID_HU["HU-27"].append(fig_de[k])
    if k == "HU17":
        EVID_HU["HU-27"].append(fig_de[k])
        EVID_HU["HU-28"].append(fig_de[k])
for k in V52:
    for h in HU_V52.get(k, []):
        EVID_HU[h].append(fig_de[k])


def estado(s):
    if s is None:
        return '<span class="b om">Nuevo</span>'
    return {"ok": '<span class="b ok">Pasa</span>', "falla": '<span class="b ko">Falla</span>',
            "error": '<span class="b ko">Error</span>', "omitida": '<span class="b om">Omit.</span>'}[s]


# ---------------------------------------------------------------------------
# Secciones
# ---------------------------------------------------------------------------
def tabla_resumen():
    filas = []
    for h in ORDEN:
        lista = por_hu.get(h, [])
        if not lista:
            continue
        cats = Counter(CAT[c["cat"]] for c in lista)
        l1 = [c for c in lista if c["c1"] is not None]
        fallas1 = sum(1 for c in l1 if c["c1"] != "ok")
        l2 = [c for c in lista if c["c2"] is not None]
        g = lambda n, lst: str(n) if lst else "—"
        filas.append(f"<tr><td class=cod>{h}</td><td>{e(HU[h])}</td><td class=n>{len(lista)}</td>"
                     f"<td class=n>{cats.get('VE', 0)}</td><td class=n>{cats.get('PA', 0)}</td><td class=n>{cats.get('CI', 0)}</td><td class=n>{cats.get('ID', 0)}</td>"
                     f"<td class=n>{g(len(l1) - fallas1, l1)}</td><td class='n {'rojo' if fallas1 else ''}'>{g(fallas1, l1)}</td>"
                     f"<td class=n>{g(sum(1 for c in l2 if c['c2'] == 'ok'), l2)}</td>"
                     f"<td class=n>{sum(1 for c in lista if c['c3'] == 'ok')}</td></tr>")
    tot = Counter(CAT[c["cat"]] for c in casos)
    filas.append(f"<tr class=tot><td colspan=2>Total</td><td class=n>{total}</td><td class=n>{tot['VE']}</td><td class=n>{tot['PA']}</td>"
                 f"<td class=n>{tot['CI']}</td><td class=n>{tot['ID']}</td><td class=n>{c1_ok}</td><td class=n>{len(en_c1) - c1_ok}</td>"
                 f"<td class=n>{c2_ok}</td><td class=n>{c3_ok}</td></tr>")
    return ("<table class=res><thead><tr><th rowspan=2>HU</th><th rowspan=2>Historia de usuario</th><th rowspan=2>Casos</th>"
            "<th colspan=4>Categoría</th><th colspan=2>Ciclo 1 (original)</th><th>Ciclo 2</th><th>Ciclo 3</th></tr>"
            "<tr><th>VE</th><th>PA</th><th>CI</th><th>ID</th><th>Pasa</th><th>Falla</th><th>Pasa</th><th>Pasa</th></tr></thead><tbody>"
            + "".join(filas) + "</tbody></table>")


def matrices():
    partes = []
    for h in ORDEN:
        lista = por_hu.get(h, [])
        if not lista:
            continue
        figs = sorted(set(EVID_HU.get(h, [])))
        ev = ("Evidencias: " + ", ".join(f"Fig. {x}" for x in figs)) if figs else ""
        filas = []
        for c in lista:
            obs = ""
            if c["c1"] not in ("ok", None) or (c["c3"] == "ok" and c["cp"] in CP_BUG and c["cp"] == "CP-HU20-06"):
                obs = CP_BUG.get(c["cp"], "")
            filas.append(f"<tr><td class=id>{c['cp']}</td><td class=c>{CAT[c['cat']]}</td><td class=c>{TIPO[c['tipo']]}</td>"
                         f"<td><b>{e(c['titulo'])}</b><br><span class=ent>{e(c['entrada'])}</span></td><td>{e(c['esperado'])}</td>"
                         f"<td class=c>{estado(c['c1'])}{'<br><span class=bug>' + obs + '</span>' if obs else ''}</td><td class=c>{estado(c['c2'])}</td>"
                         f"<td class=c>{estado(c['c3'])}</td></tr>")
        partes.append(f"<h3>{h} · {e(HU[h])}</h3><p class=ev>{len(lista)} casos. {ev}</p>"
                      "<table class=mat><thead><tr><th style='width:14%'>ID</th><th style='width:4%'>Cat.</th><th style='width:4%'>Tipo</th>"
                      "<th style='width:35%'>Caso de prueba y datos de entrada</th><th style='width:25%'>Resultado esperado</th>"
                      "<th style='width:6%'>Ciclo 1</th><th style='width:6%'>Ciclo 2</th><th style='width:6%'>Ciclo 3</th></tr></thead><tbody>" + "".join(filas) + "</tbody></table>")
    return "".join(partes)


def tabla_bugs():
    filas = "".join(
        f"<tr><td class=id>{b[0]}</td><td class=cod>{b[1].replace(' / ', '<br>')}</td><td class='sev {b[2].lower()}'>{b[2]}</td><td>{e(b[3])}</td><td>{e(b[4])}</td>"
        f"<td>{e(b[5])}</td><td class=id>{'<br>'.join(b[6])}<br>Fig. {fig_de[b[0]]}</td></tr>" for b in BUGS)
    return ("<table class=bugs><thead><tr><th style='width:7%'>ID</th><th style='width:6%'>HU</th><th style='width:7%'>Severidad</th><th style='width:32%'>Descripción</th>"
            "<th style='width:15%'>Causa</th><th style='width:22%'>Corrección</th><th style='width:11%'>Detectado por</th></tr></thead><tbody>" + filas + "</tbody></table>")


NOTAS = {
    ("antes", "BUG-01"): "Sin ningún aviso: el sistema aceptó −2,50 m y calculó una fecha comprometida.",
    ("despues", "BUG-04"): "El tablero se muestra con el año por defecto (2025), sin error del servidor.",
    ("despues", "BUG-12"): "Se muestra el programa de hoy, sin error del servidor.",
    ("despues", "BUG-11"): "La pantalla de materia prima funciona: el nivel de servicio no cambió (0,95).",
    ("despues", "BUG-15"): "Gerencia General ve sus indicadores de solo lectura; ya no aparece el aviso de rol.",
}


def obs(r):
    if not r:
        return "—"
    if r.get("error_servidor"):
        return "Error del servidor (500): la página no se puede usar."
    m = r.get("mensajes", []) + r.get("errores_formulario", [])
    texto = "; ".join(x.replace("\n", " ") for x in m)[:260]
    return e(NOTAS.get((r["fase"], r["id"]), texto or "Sin aviso."))


# Resumen legible de aserciones cuya salida original incluye el HTML completo de la página
RESUMEN_C1 = {
    "CP-HU20-06": "Navegador, ciclo 3: «Valor inválido para anio-base-pronostico.; Valor inválido para ml-por-corrida-vigueta.» al guardar la pantalla de parámetros sin cambios.",
    "CP-HU10-08": "Caso agregado con la tolerancia de 0,01 m por hilera (antes la tolerancia era de 5 cm por hilera y el exceso de 0,02 m se aceptaba).",
    "CP-HU10-04": "AssertionError: la página mostró el mensaje técnico «invalid literal for int() with base 10: 'ciento sesenta'».",
    "CP-HU15-02": "AssertionError: (d̄, σd, L) = (8.800; 4.749,7; 2) ≠ (11.000; 2.000; 2). El día en curso entró como consumo 0: SS = 11.048,7 kg en vez de 4.652,35 kg.",
}


def evidencia_automatizada(b):
    """Para defectos verificados solo con pruebas automáticas: aserción del ciclo 1 y resultado del ciclo 2."""
    filas = []
    for cp in b[6]:
        caso = next(c for c in casos if c["cp"] == cp)
        r1 = next((r for r in C1 if clave_ciclo(r) == cp), None)
        detalle = RESUMEN_C1.get(cp) or (" ".join(r1["detalle"].split())[:300] if r1 else "")
        filas.append(f"<tr><td class=id>{cp}</td><td>{e(caso['titulo'])}<br><span class=ent>{e(caso['entrada'])}</span></td>"
                     f"<td><code style='font-size:7pt'>{e(detalle)}</code></td><td class=c>{estado(caso['c3'])}</td></tr>")
    return ("<table><thead><tr><th>Caso</th><th style='width:34%'>Entrada</th><th>Antes de corregir: aserción que falló</th><th>Ciclo 3</th></tr></thead><tbody>"
            + "".join(filas) + "</tbody></table>")


def evidencias_bugs():
    partes = []
    for b in BUGS:
        a, d = EV["antes"].get(b[0]), EV["despues"].get(b[0])
        if not a or not d:
            partes.append(f"<div class=fig><h4>Figura {fig_de[b[0]]}. {b[0]} — evidencia de la prueba automatizada</h4>"
                          f"<p class=pie>{e(b[3])}</p>{evidencia_automatizada(b)}</div>")
            continue
        extra = ""
        if b[0] == "BUG-11":
            a2, d2 = EV["antes"].get("BUG-11a"), EV["despues"].get("BUG-11a")
            extra = (f"<div class=par><div><img src='evidencias/{a2['captura']}'><p class=pie><b>Antes:</b> {obs(a2)}</p></div>"
                     f"<div><img src='evidencias/{d2['captura']}'><p class=pie><b>Después:</b> {obs(d2)}</p></div></div>")
        partes.append(
            f"<div class=fig><h4>Figura {fig_de[b[0]]}. {b[0]} — {e(a['titulo'])}</h4>{extra}"
            f"<div class=par><div><img src='evidencias/{a['captura']}'><p class=pie><b>Antes (ciclo 1):</b> {obs(a)}</p></div>"
            f"<div><img src='evidencias/{d['captura']}'><p class=pie><b>Después:</b> {obs(d)}</p></div></div>"
            f"<p class=fuente>Fuente: {e(d.get('fuente', LEYENDA))}</p></div>")
    return "".join(partes)


def evidencias_exito():
    partes = []
    for k in EXITO:
        r = EV["despues"][k]
        partes.append(f"<div class='fig sola'><h4>Figura {fig_de[k]}. {e(k)} — {e(r['titulo'])}</h4>"
                      f"<img src='evidencias/{r['captura']}'><p class=pie>Usuario de prueba del rol correspondiente · {e(r['url'])}"
                      f"{' · ' + obs(r) if r.get('mensajes') or r.get('errores_formulario') else ''}</p>"
                      f"<p class=fuente>Fuente: {e(r.get('fuente', LEYENDA))}</p></div>")
    return "".join(partes)


def evidencias_v52():
    partes = []
    for k in V52:
        r = EV["despues"][k]
        hus = ", ".join(HU_V52.get(k, []))
        partes.append(f"<div class='fig sola'><h4>Figura {fig_de[k]}. {e(k)} ({hus}) — {e(r['titulo'])}</h4>"
                      f"<img src='evidencias/{r['captura']}'><p class=pie>{e(r['url'])}"
                      f"{' · ' + obs(r) if r.get('mensajes') or r.get('errores_formulario') else ''}</p>"
                      f"<p class=fuente>Fuente: {e(r.get('fuente', LEYENDA))}</p></div>")
    return "".join(partes)


def tabla_oraculos():
    filas = []
    for tabla, texto, cps in ORACULOS:
        ids = [x.strip() for x in cps.replace("CP-HU30-01, 02, 04", "CP-HU30-01, CP-HU30-02, CP-HU30-04").split(",")]
        est = [c["c3"] for c in casos if c["cp"] in ids]
        resultado = estado("ok") if est and all(x == "ok" for x in est) else estado("falla")
        filas.append(f"<tr><td class=cod>{tabla}</td><td>{e(texto)}</td><td class=id>{e(cps)}</td><td class=c>{resultado}</td></tr>")
    return ("<table><thead><tr><th style='width:15%'>Fuente</th><th>Valor publicado en el Capítulo V</th><th style='width:16%'>Caso</th>"
            "<th style='width:8%'>Ciclo 3</th></tr></thead><tbody>" + "".join(filas) + "</tbody></table>")


def tabla_cobertura():
    grupos = defaultdict(lambda: [0, 0])
    for archivo, datos in COB["files"].items():
        partes = Path(archivo).parts
        app = partes[1] if len(partes) > 1 else archivo
        nombre = partes[-1]
        clave = f"{app}/{nombre}" if nombre in ("corte.py", "secuenciacion.py", "cambios.py", "inventarios.py", "servicios.py",
                                                "pronostico.py", "maestro.py", "regla_corte.py", "planificacion.py",
                                                "tablero.py") else app
        grupos[clave][0] += datos["summary"]["num_statements"]
        grupos[clave][1] += datos["summary"]["covered_lines"]
    filas = "".join(f"<tr><td>{k}</td><td class=n>{v[0]}</td><td class=n>{v[1]}</td><td class=n>{100 * v[1] / v[0]:.0f} %</td></tr>"
                    for k, v in sorted(grupos.items()) if v[0])
    t = COB["totals"]
    filas += f"<tr class=tot><td>Total</td><td class=n>{t['num_statements']}</td><td class=n>{t['covered_lines']}</td><td class=n>{t['percent_covered']:.0f} %</td></tr>"
    return "<table class=cob><thead><tr><th>Módulo</th><th>Sentencias</th><th>Ejecutadas</th><th>Cobertura</th></tr></thead><tbody>" + filas + "</tbody></table>"


tipos = Counter(c["tipo"] for c in casos)
sev = Counter(b[2] for b in BUGS)
import re
seg2 = float(re.search(r"Ran \d+ tests in ([\d.]+)s", (AQUI / "ejecucion_2_despues_de_correcciones.txt").read_text()).group(1))
seg3 = float(re.search(r"Ran \d+ tests in ([\d.]+)s", (AQUI / "ejecucion_3_capitulo_V.txt").read_text()).group(1))

CSS = """
@page { size: A4; margin: 18mm 15mm 18mm 15mm; }
body { font-family: 'DejaVu Sans', Arial, sans-serif; font-size: 9.6pt; color: #1d2733; line-height: 1.42; }
h1 { font-size: 19pt; color: #1f4e79; margin: 0 0 4mm; }
h2 { font-size: 14pt; color: #1f4e79; border-bottom: 1.5px solid #1f4e79; padding-bottom: 1.5mm; margin: 7mm 0 3mm; break-after: avoid; }
h3 { font-size: 11pt; color: #163a5a; margin: 5mm 0 1mm; break-after: avoid; }
h4 { font-size: 9.6pt; margin: 0 0 2mm; color: #163a5a; }
p { margin: 0 0 2.4mm; text-align: justify; }
table { width: 100%; border-collapse: collapse; margin: 2mm 0 4mm; font-size: 8.2pt; }
th { background: #1f4e79; color: #fff; font-weight: 600; padding: 1.6mm 1.4mm; text-align: left; vertical-align: bottom; }
td { border-bottom: 0.6px solid #c9d3de; padding: 1.3mm 1.4mm; vertical-align: top; }
tr { break-inside: avoid; }
thead { display: table-header-group; }
td.n, th.n { text-align: right; font-variant-numeric: tabular-nums; }
td.c { text-align: center; }
td.id, td.cod { white-space: nowrap; } td.id { font-family: 'DejaVu Sans Mono', monospace; font-size: 7.4pt; white-space: nowrap; }
.tot td { font-weight: 700; background: #eef3f8; }
.rojo { color: #b3261e; font-weight: 700; }
.b { display: inline-block; border-radius: 2px; padding: 0.2mm 1.4mm; font-size: 7.2pt; font-weight: 700; }
.b.ok { background: #dcefe2; color: #1b6b35; } .b.ko { background: #f8d7d5; color: #9b1c14; } .b.om { background: #eee; }
.bug { white-space: nowrap; font-size: 7pt; color: #9b1c14; font-weight: 700; }
.ent { color: #4b5a6a; }
.ev { font-size: 8pt; color: #4b5a6a; margin-bottom: 1mm; }
.sev { font-weight: 700; } .sev.crítica { color: #9b1c14; } .sev.alta { color: #c25a00; } .sev.media { color: #7a6400; }
.portada { height: 255mm; display: flex; flex-direction: column; justify-content: space-between; break-after: page; }
.portada .inst { text-align: center; font-size: 11pt; letter-spacing: .04em; }
.portada .centro { text-align: center; }
.portada .centro h1 { font-size: 22pt; margin-bottom: 6mm; }
.portada .proy { font-size: 10.5pt; font-style: italic; max-width: 150mm; margin: 0 auto; }
.portada .datos { font-size: 10pt; margin-left: 85mm; line-height: 1.7; }
.kpis { display: flex; gap: 3mm; margin: 3mm 0 4mm; }
.kpi { flex: 1; border: 1px solid #c9d3de; border-radius: 2mm; padding: 2.5mm; }
.kpi .v { font-size: 17pt; font-weight: 700; color: #1f4e79; line-height: 1.1; } .kpi .l { font-size: 7.6pt; color: #4b5a6a; }
.fig { break-inside: avoid; margin: 0 0 6mm; }
.par { display: flex; gap: 3mm; margin-bottom: 2mm; }
.par > div { flex: 1; min-width: 0; }
.par img { width: 100%; max-height: 62mm; object-fit: contain; object-position: top; border: 0.6px solid #9fb3c8; }
.sola img { display: block; max-width: 100%; max-height: 118mm; margin: 0 auto; border: 0.6px solid #9fb3c8; }
.pie { font-size: 7.6pt; color: #33414f; margin: 1mm 0 0; text-align: left; }
.fuente { font-size: 7.4pt; color: #4b5a6a; font-style: italic; margin: 0.6mm 0 0; text-align: left; }
.leyenda { font-size: 8pt; color: #33414f; background: #f4f7fa; border-left: 3px solid #1f4e79; padding: 2mm 3mm; margin: 2mm 0 3mm; }
.formula { font-family: 'DejaVu Serif', serif; }
ul { margin: 0 0 2.4mm 5mm; padding: 0; } li { margin-bottom: 1mm; }
.salto { break-before: page; }
.indice td { border: none; padding: 0.6mm 1mm; font-size: 9.4pt; }
"""

contenido = f"""<!doctype html><html lang=es><head><meta charset=utf-8><title>Informe de pruebas de software — Sistema PRETENSA</title><style>{CSS}</style></head><body>

<div class=portada>
  <div class=inst>UNIVERSIDAD PRIVADA DEL VALLE — SEDE LA PAZ<br>Ingeniería Industrial y de Sistemas</div>
  <div class=centro>
    <h1>Informe del Plan y Matriz de Ejecución de Pruebas de Software</h1>
    <p style="text-align:center;font-size:12pt;margin-bottom:8mm">Sistema web de gestión del proceso productivo, control de inventarios y seguimiento de pedidos</p>
    <p class=proy>Proyecto: Propuesta de gestión del proceso productivo, control de inventarios y seguimiento de pedidos para la mejora de la eficiencia operativa mediante un sistema web. Caso: Pretensa, La Paz – 2026</p>
  </div>
  <div class=datos>
    <b>Estudiante:</b> Andres Sebastian Leon Acebey<br>
    <b>Tutora:</b> Ing. Ximena Uzcamayta Urizacari<br>
    <b>Versión probada:</b> repositorio Pretensa_taller, rama main (alineada con el Capítulo V, versión 52)<br>
    <b>Fechas de ejecución:</b> ciclos 1 y 2, 17 de noviembre de 2026; ciclo 3, 30 de noviembre de 2026
  </div>
  <div class=inst>La Paz – Bolivia<br>2026</div>
</div>

<h2>Contenido</h2>
<table class=indice><tbody>
<tr><td>1.</td><td>Objetivo y alcance</td></tr><tr><td>2.</td><td>Plan de pruebas de software</td></tr>
<tr><td>3.</td><td>Resumen de la ejecución</td></tr><tr><td>4.</td><td>Matriz de ejecución por historia de usuario</td></tr>
<tr><td>5.</td><td>Precisión de los algoritmos, oráculos del Capítulo V y datos reales</td></tr><tr><td>6.</td><td>Registro de defectos, correcciones y cambios de requisitos</td></tr>
<tr><td>7.</td><td>Cobertura de código</td></tr><tr><td>8.</td><td>Evidencias de prueba</td></tr>
<tr><td>9.</td><td>Conclusiones y recomendaciones</td></tr><tr><td>A.</td><td>Anexo: reproducción de las pruebas</td></tr>
</tbody></table>

<h2>1. Objetivo y alcance</h2>
<p><b>Objetivo.</b> Validar la calidad, la estabilidad y la integridad del sistema web PRETENSA frente a casos de uso límite y datos reales de la empresa, verificando la validación de los datos de entrada (rangos y tipos), la precisión de los algoritmos de cálculo industrial y el comportamiento de la interfaz, y registrar la evidencia de los casos exitosos y de la corrección de los errores encontrados.</p>
<p><b>Alcance.</b> Las 31 historias de usuario: HU-01 a HU-23 de los cuatro primeros sprints (seguimiento de pedidos, producción, inventario, tablero, reportes, roles y administración) y HU-24 a HU-31 del sprint 5, que alinea el sistema con los procedimientos propuestos en el Capítulo V (versión 52): ciclo de estados y fecha comprometida, alertas y cambios de fecha, pronóstico y programa maestro con capacidad parametrizada, secuenciación quincenal y cambio estandarizado, regla de combinación de longitudes, inventario por tres puntos y tablero de 13 indicadores. Incluye los algoritmos de cálculo industrial, sus oráculos con los valores publicados en las Tablas 5.1 a 5.12 y el registro real de producción 2025 (468 registros). Quedan fuera las funciones que el proyecto no interviene: cotización, venta y facturación (Odoo 9.0), mantenimiento y la línea de EPS; tampoco se hacen pruebas de carga, porque el sistema atiende a 8 roles en una sola planta.</p>

<h2>2. Plan de pruebas de software</h2>
<h3>2.1 Niveles de prueba</h3>
<table><thead><tr><th style="width:17%">Nivel</th><th style="width:41%">Qué se prueba</th><th style="width:30%">Cómo</th><th class=n>Casos</th></tr></thead><tbody>
<tr><td><b>Unitarias</b></td><td>Los algoritmos puros (corte 1D, secuenciación, cambios mínimos, ROP/SS, ABC, stock de emergencia) y reglas aisladas (FIFO, normas de resistencia, remanente evitable).</td><td>Funciones aisladas con valores conocidos, contra oráculos de fuerza bruta y con pruebas aleatorias con semilla fija.</td><td class=n>{tipos['Unitaria']}</td></tr>
<tr><td><b>Integración</b></td><td>Servicios con la base de datos: cierre de corrida → consumo por lote → producto terminado → estado del pedido; promesa de entrega con la ocupación real; importación del Excel 2025; flujo completo de 6 roles.</td><td>Casos con base de datos de prueba y catálogo real cargado (comando <i>sembrar</i>).</td><td class=n>{tipos['Integración']}</td></tr>
<tr><td><b>Caja negra</b></td><td>Cada formulario y pantalla tal como lo usa cada rol: datos válidos, inválidos, límites, tipos incorrectos, permisos y mensajes.</td><td>Peticiones HTTP con el cliente de prueba de Django sin conocer el código interno, y escenarios en el navegador Chromium (Playwright) con capturas.</td><td class=n>{tipos['Caja negra']}</td></tr>
</tbody></table>
<p>Además, {len(EV['despues'])} escenarios de caja negra se ejecutaron en el navegador real para generar las evidencias (sección 8): los escenarios de los defectos antes y después de la corrección, un caso exitoso por historia de usuario y {len(V52)} escenarios de los procedimientos del Capítulo V. Todas las capturas indican al pie la fuente de los datos.</p>

<h3>2.2 Técnicas de diseño de casos</h3>
<ul>
<li><b>Partición de equivalencia:</b> por cada dato de entrada, una clase válida y las inválidas (negativo, cero, texto, vacío, formato incorrecto, fuera de rango, fecha futura o anterior).</li>
<li><b>Análisis de valores límite:</b> justo en el límite y un paso fuera de él: 140 y 141 piezas de saldo; 20,99 y 21,00 MPa; 3,49 / 3,50 / 5,00 / 5,01 m; pieza de 161,25 y 161,26 m; exceso de 0,01 y 0,02 m por hilera; señal de rastreo ±4; semáforo a 10 % de la meta; confirmación en sábado; comprometido hoy y ayer.</li>
<li><b>Oráculos de referencia:</b> los algoritmos se comparan con una solución exacta por fuerza bruta (número mínimo de corridas, mínimo de cambios, mejor relleno), con el cálculo directo de la fórmula (ROP) y con los valores publicados en el Capítulo V (Tablas 5.1 a 5.12).</li>
<li><b>Pruebas aleatorias con semilla fija:</b> cientos de instancias reproducibles para verificar invariantes (demanda cubierta, capacidad respetada, nunca peor que FFD, agrupar nunca atrasa más que EDD).</li>
<li><b>Datos reales:</b> el registro de producción 2025 de la empresa como prueba de aceptación y para someter el optimizador a los patrones reales de corte.</li>
<li><b>Pruebas de rol y permisos:</b> cada rol frente a funciones propias y ajenas (403).</li>
</ul>

<h3>2.3 Criterios de calidad (ISO/IEC 25010)</h3>
<table><thead><tr><th style="width:24%">Característica</th><th style="width:30%">Subcaracterística evaluada</th><th>Cómo se verifica en esta matriz</th></tr></thead><tbody>
<tr><td>Adecuación funcional</td><td>Completitud, corrección y pertinencia</td><td>Un conjunto de casos por historia; precisión de algoritmos contra oráculos; cifras del diagnóstico reproducidas con los datos reales.</td></tr>
<tr><td>Fiabilidad</td><td>Madurez y tolerancia a fallos</td><td>Ninguna entrada, por absurda que sea, debe producir un error del servidor (500); operaciones atómicas.</td></tr>
<tr><td>Seguridad</td><td>Confidencialidad, integridad, responsabilidad</td><td>403 por rol, redirección segura al ingresar, búsquedas con inyección SQL, auditoría de cambios, saldos que solo cambian por movimientos.</td></tr>
<tr><td>Usabilidad</td><td>Protección contra errores del usuario, operabilidad</td><td>Mensajes claros en español en lugar de errores técnicos; validación antes de guardar; avisos de interfaz.</td></tr>
<tr><td>Mantenibilidad</td><td>Capacidad de ser probado, modificabilidad</td><td>Pruebas automáticas reproducibles con un comando; cobertura de código medida.</td></tr>
</tbody></table>

<h3>2.4 Entorno y datos de prueba</h3>
<table><tbody>
<tr><td style="width:28%"><b>Software</b></td><td>Python 3.13, Django 5.2.18, SQLite (base en memoria para las pruebas), PuLP 2.9 con el solver CBC, ReportLab, openpyxl, Playwright con Chromium, coverage 7.17.</td></tr>
<tr><td><b>Datos de catálogo</b></td><td>Catálogo real (7 pistas, 16 productos, 5 insumos, dosificaciones de septiembre de 2026, proveedores, parámetros), roles y usuarios de prueba.</td></tr>
<tr><td><b>Datos reales</b></td><td>Registro de producción 2025 de Pretensa (hoja PRODUCCIÓN, 468 registros; hoja Resistencias, 1.335 resultados de ensayo).</td></tr>
<tr><td><b>Datos de demostración</b></td><td>Un mes de operación ficticia (pedidos con códigos SO inventados, clientes por código), usado para las capturas en el navegador.</td></tr>
</tbody></table>

<h3>2.5 Procedimiento, criterios de aceptación y severidad</h3>
<p><b>Procedimiento.</b> (1) Diseño de los casos por historia de usuario. (2) <b>Ciclo 1:</b> ejecución sobre el código original (versión de la entrega anterior) y registro de cada fallo. (3) Análisis de cada fallo para separar defectos del sistema de errores del propio caso de prueba. (4) Corrección de los defectos. (5) <b>Ciclo 2:</b> reejecución completa (regresión) sobre el código corregido y repetición en el navegador de los escenarios de los defectos. (6) <b>Ciclo 3:</b> tras alinear el sistema con el Capítulo V (versión 52), casos nuevos para HU-24 a HU-31 y para los criterios modificados de HU-02, HU-04 y HU-18, pruebas oráculo con las tablas del capítulo, ajuste documentado de los casos de regresión cuyo resultado esperado cambió por los nuevos requisitos (sección 6.2), reejecución completa con medición de cobertura y nuevas evidencias en el navegador.</p>
<p><b>Criterios de aceptación.</b> El 100 % de los casos pasa en el ciclo 2; ninguna entrada produce un error del servidor; todos los defectos críticos y altos quedan corregidos y verificados; cobertura de sentencias ≥ 80 % en el código de la aplicación y ≥ 90 % en los algoritmos.</p>
<p><b>Severidad.</b> <b>Crítica:</b> deja fuera de servicio una función o produce resultados numéricos falsos (inventario, costos). <b>Alta:</b> error del servidor o dato inconsistente que afecta a un indicador. <b>Media:</b> dato inválido aceptado o mensaje confuso, sin efecto inmediato en los cálculos.</p>
<div class=leyenda><b>Leyenda de las matrices.</b> Categoría: <b>VE</b> validación de entrada (rangos y tipos) · <b>PA</b> precisión del algoritmo · <b>CI</b> comportamiento de la interfaz · <b>ID</b> integridad de datos. Tipo: <b>U</b> unitaria · <b>I</b> integración · <b>CN</b> caja negra. Ciclo 1 = código original; Ciclo 2 = código corregido (17/11); Ciclo 3 = sistema alineado con el Capítulo V (30/11). «Nuevo» = el caso no existía en ese ciclo. Los casos CP-REG son las pruebas de los sprints anteriores, que se conservan como pruebas de regresión.</div>

<h2 class=salto>3. Resumen de la ejecución</h2>
<div class=kpis>
<div class=kpi><div class=v>{total}</div><div class=l>casos de prueba automatizados<br>({nuevos_v52} nuevos del Capítulo V)</div></div>
<div class=kpi><div class=v>{c1_ok} / {len(en_c1)}</div><div class=l>pasan en el ciclo 1<br>(código original)</div></div>
<div class=kpi><div class=v>{c2_ok} / {len(en_c2)}</div><div class=l>pasan en el ciclo 2<br>(código corregido)</div></div>
<div class=kpi><div class=v>{c3_ok} / {total}</div><div class=l>pasan en el ciclo 3<br>(Capítulo V, versión 52)</div></div>
<div class=kpi><div class=v>{len(BUGS)}</div><div class=l>defectos encontrados y corregidos<br>({sev['Crítica']} críticos, {sev['Alta']} altos, {sev['Media']} medios)</div></div>
<div class=kpi><div class=v>{COB['totals']['percent_covered']:.0f} %</div><div class=l>cobertura de sentencias<br>del código de la aplicación</div></div>
</div>
<p>En el ciclo 1, {len(en_c1) - c1_ok} casos fallaron sobre el código original. Cada fallo se analizó: todos corresponden a uno de los defectos BUG-01 a BUG-15 de la sección 6 (BUG-15 se encontró en las pruebas en el navegador y se añadieron los casos CP-HU19-02 y CP-HU19-03 para cubrirlo). En el ciclo 2 los {len(en_c2)} casos de ese momento pasan, en {seg2:.0f} s. En el ciclo 3 se agregaron {nuevos_v52} casos para los procedimientos del Capítulo V; la prueba en el navegador encontró un defecto más (BUG-16), que se corrigió con su caso CP-HU20-06, y los {total} casos pasan, en {seg3:.0f} s. A lo largo de los ciclos aparecieron {len(DEFECTOS_PRUEBA)} errores en el diseño de los propios casos de prueba, que se documentan aparte para no confundirlos con defectos del sistema. Las pruebas de precisión ejecutan, además, más de 1.450 instancias aleatorias y comparan el sistema contra soluciones exactas y contra los valores publicados en el Capítulo V.</p>
{tabla_resumen()}

<h2 class=salto>4. Matriz de ejecución por historia de usuario</h2>
<p>Cada fila es un caso automatizado. La ficha (categoría, tipo, entrada y resultado esperado) está escrita en el propio código de la prueba y el resultado de cada ciclo proviene directamente de la ejecución (archivos <i>resultados_pruebas_antes.json</i> y <i>resultados_pruebas.json</i>); no se transcribió a mano. Cuando un caso falló en el ciclo 1 se indica el defecto que lo explica.</p>
{matrices()}

<h2 class=salto>5. Precisión de los algoritmos matemáticos y datos reales</h2>
<table><thead><tr><th style="width:23%">Algoritmo</th><th style="width:38%">Prueba de precisión</th><th>Resultado</th></tr></thead><tbody>
<tr><td>Combinación de longitudes (Gilmore–Gomory + FFD/BFD)</td><td>150 instancias aleatorias comparadas con el número mínimo exacto de corridas obtenido por búsqueda exhaustiva (CP-ALG-01); 200 demandas realistas verificando invariantes (CP-ALG-02); valor límite de 161,00 / 161,01 m (CP-ALG-03).</td><td>Óptimo en las 150 instancias. En las 200 demandas: demanda siempre cubierta, sobra solo el redondeo a hileras, remanente ≥ mínimo técnico y nunca peor que FFD.</td></tr>
<tr><td>Relleno con stock (mochila no acotada)</td><td>300 sobrantes de 0 a 30 m comparados con la mejor combinación por fuerza bruta (CP-ALG-04).</td><td>Aprovechamiento máximo en los 300 casos; nunca excede el sobrante.</td></tr>
<tr><td>Cambios mínimos (programación dinámica)</td><td>300 secuencias de 1 a 4 meses comparadas con todas las permutaciones posibles (CP-ALG-05); 100 historiales: mínimos ≤ reales (CP-ALG-06).</td><td>Coincide con la fuerza bruta en los 300 casos.</td></tr>
<tr><td>Programación con capacidad (EDD y agrupada)</td><td>100 conjuntos de 5 a 40 corridas (CP-ALG-07) y 100 de extrusora con 3 moldes (CP-ALG-08).</td><td>Nunca dos corridas en la misma pista y día, ni más corridas que la capacidad de cada máquina; agrupar nunca aumenta las corridas atrasadas ni el atraso total.</td></tr>
<tr><td>Punto de reorden y stock de seguridad</td><td>200 series aleatorias frente al cálculo directo de <span class=formula>ROP = d̄·L + z·σd·√L</span> (CP-ALG-09); límites del nivel de servicio (CP-ALG-10); valor manual con movimientos reales (CP-HU15-02).</td><td>Error &lt; 10⁻⁶. El caso con movimientos reales detectó el defecto BUG-10 (SS sobreestimado en 137 %).</td></tr>
<tr><td>ABC y stock de emergencia</td><td>Límites 80 % / 95 % y 3,49 / 3,50 / 5,00 / 5,01 m (CP-ALG-11, CP-ALG-12).</td><td>Clases y piezas correctas en todos los límites.</td></tr>
</tbody></table>
<h3>5.1 Prueba con los datos reales de 2025</h3>
<p>El sistema importa el registro de producción 2025 y reproduce las cifras del diagnóstico: 468 registros (455 corridas), 834.887,7 ml producidos, 11.300,9 m de remanente (1,34 %), 83 cambios de máquina (mínimo 33), 76 de molde (mínimo 32) y 97 h evitables (CP-REAL-03 y CP-REG). Con los mínimos técnicos de la Tabla 4.3 (1,70; 3,75; 1,70; 5,67 y 6,50 m), el remanente evitable del registro completo es de 2.137,7 m; el Capítulo V proyecta 2.209 m aplicando al remanente anual la fracción de la muestra. La reimportación no duplica datos (CP-REAL-01) y todos los registros cumplen los rangos de tipo y valor (CP-REAL-02). Las 218 corridas reales de un solo producto que respetan el mínimo técnico se volvieron a cortar con el optimizador: en todas cabe la demanda en una corrida con un remanente igual o menor que el real (CP-REAL-04).</p>
<p><b>Consistencia física del registro manual (CP-REAL-05).</b> En el Excel, la «Longitud de pista» es (A + C + D + E) / hileras, donde A son los metros sin observación, C el remanente total, D la merma del producto observado y E los metros recuperados del observado; se compara con el «Comparativo» (165 o 184,8 m). Por hilera y con una tolerancia de 0,01 m, 439 registros cuadran, 1 excede la pista (n.º 88, +0,375 m) y 28 no llegan, 26 de ellos en pistas combinadas, cuyas dos mitades se registran por separado; de los dos restantes, el n.º 342 tiene el total de metros escrito a mano como 1. Los 72 valores del tipo 165,00000000000003 son redondeo binario y quedan dentro de la tolerancia. El sistema aplica la misma regla al cierre de la corrida (BUG-06, CP-HU10-05 y CP-HU10-08).</p>
<h3>5.2 Oráculos del Capítulo V (versión 52)</h3>
<p>Cada procedimiento propuesto se verifica con los valores que publica el capítulo. Las Tablas 5.11 y 5.12 se comparan con ±1 kg porque están calculadas con la demanda diaria redondeada (TD-05); la Tabla 5.9 se reproduce con los criterios del sistema y la diferencia con el documento, menor a un punto, se explica por la forma de aplicar el tope del 5 % y de definir la medida estándar de los premoldeados (TD-06, cerrado).</p>
{tabla_oraculos()}

<h2 class=salto>6. Registro de defectos y correcciones</h2>
<p>Todos los defectos se corrigieron y se verificaron con los mismos casos que los detectaron y en el navegador (sección 8.1): BUG-01 a BUG-15 en el ciclo 2 y BUG-16 en el ciclo 3. Estado de los {len(BUGS)} defectos: <b>corregido y verificado</b>.</p>
{tabla_bugs()}
<h3>6.1 Errores en el diseño de los casos de prueba</h3>
<p>No son defectos del sistema: el sistema era correcto y lo que estaba mal era el valor esperado del caso. Se corrigieron los casos y se dejan registrados por transparencia.</p>
<table><thead><tr><th>ID</th><th>Caso</th><th style="width:58%">Qué pasó</th><th>Corrección del caso</th></tr></thead><tbody>
{''.join(f"<tr><td class=id>{d[0]}</td><td class=id>{d[1]}</td><td>{e(d[2])}</td><td>{e(d[3])}</td></tr>" for d in DEFECTOS_PRUEBA)}
</tbody></table>
<p>Además, tres pruebas de regresión del sprint 4 se ajustaron a las nuevas reglas, porque usaban despachos con fecha futura o consumos del día en curso, que ahora el sistema rechaza o no cuenta (CP-REG de HU-04, HU-08 y E2E).</p>
<h3>6.2 Cambios de requisitos del Capítulo V (versión 52)</h3>
<p>Al alinear el sistema con el Capítulo V cambió el resultado esperado de algunos casos de regresión. No son defectos: el comportamiento anterior era correcto para los requisitos anteriores. Cada caso conserva su identificador y su ficha describe el requisito vigente.</p>
<table><thead><tr><th style="width:55%">Requisito nuevo o modificado</th><th>Casos ajustados</th></tr></thead><tbody>
{''.join(f"<tr><td>{e(a)}</td><td class=id style='white-space:normal'>{e(b)}</td></tr>" for a, b in CAMBIOS_V52)}
</tbody></table>

<h2>7. Cobertura de código</h2>
<p>Medida con coverage.py durante el ciclo 3, sobre el código de la aplicación (se excluyen las migraciones y el generador de datos de demostración).</p>
{tabla_cobertura()}

<h2 class=salto>8. Evidencias de prueba</h2>
<h3>8.1 Corrección de errores: antes y después</h3>
<p>Cada figura muestra el mismo escenario ejecutado en el navegador sobre el código original (izquierda) y sobre el código actual (derecha), con el mensaje que mostró el sistema. Los defectos BUG-02, BUG-05, BUG-09, BUG-10 y BUG-16 se evidencian con la salida de su prueba automatizada. En BUG-14 se desactivó la validación del navegador para simular una petición manipulada; el servidor debe validar por su cuenta. Las capturas usan la base de demostración del sistema y lo indican al pie.</p>
{evidencias_bugs()}
<h3 class=salto>8.2 Casos exitosos por historia de usuario</h3>
{evidencias_exito()}
<h3 class=salto>8.3 Procedimientos del Capítulo V (versión 52)</h3>
<p>Escenarios ejecutados en el navegador con los roles que usan cada procedimiento. Las tablas que dependen solo de los datos de la empresa (pronóstico, programa maestro, ventanas de agrupamiento y regla de combinación sobre el registro 2025) reproducen los valores publicados; el resto usa la base de demostración, como se indica al pie de cada figura.</p>
{evidencias_v52()}

<h2 class=salto>9. Conclusiones y recomendaciones</h2>
<ul>
<li><b>Adecuación funcional:</b> las 31 historias de usuario cumplen sus criterios de aceptación: {c3_ok} de {total} casos pasan en el ciclo 3.</li>
<li><b>Alineación con el Capítulo V:</b> el sistema reproduce los valores publicados en las Tablas 5.1 a 5.5, 5.8, 5.11 y 5.12 (sección 5.2) y aplica el ciclo de estados del Cuadro 5.3, la regla de la fecha comprometida, las alertas, la regla quincenal, la regla de combinación, la política por clase del Cuadro 5.2 y los 13 indicadores de la Tabla 5.14.</li>
<li><b>Precisión:</b> los algoritmos de corte, cambios mínimos y relleno dan la solución óptima en todas las instancias comparadas con la fuerza bruta, y el sistema reproduce con exactitud las cifras del diagnóstico con los datos reales de 2025.</li>
<li><b>Estabilidad:</b> las pruebas de límites encontraron {len(BUGS)} defectos; los tres críticos afectaban al cálculo del stock de seguridad, a la consistencia del corte y a la disponibilidad de las pantallas de inventario. Tras la corrección, ninguna entrada inválida produce un error del servidor.</li>
<li><b>Integridad:</b> el sistema ya no acepta datos físicamente imposibles (longitudes, resistencias, fechas, piezas que no caben en la pista por más de 0,01 m por hilera); en el registro manual de 2025, uno excedía la pista y 28 no la completaban, 26 de ellos por registrarse por separado las dos mitades de una pista combinada.</li>
<li><b>Pendientes de la empresa:</b> (1) confirmar si la corrida por día es de la planta o de cada máquina y registrarlo en Capacidad de la planta (con una por día de planta, todos los meses quedan sin capacidad); (2) la pregunta 4, si se puede vender 5,20 m en lugar de 4,80 m (base de la regla de combinación); (3) la pregunta 8, la meta de cumplimiento de los premoldeados y la tolerancia de la diferencia de inventario; (4) decidir si se unifica con el documento la forma de aplicar el tope del 5 % y la medida estándar de los premoldeados (TD-06).</li>
<li><b>Recomendaciones:</b> (1) ejecutar <i>python manage.py test tests</i> antes de cada cambio; (2) validar en planta los parámetros supuestos (ancho de corte, muestra de laboratorio, plazos de los tres puntos, costo de pedir); (3) programar <i>python manage.py alertas_diarias</i> cada mañana; (4) completar la prueba de usabilidad con los usuarios de cada rol (cuestionario SUS) antes de la implantación; (5) en producción, usar DEBUG=False.</li>
</ul>

<h2>A. Anexo: reproducción de las pruebas</h2>
<table><tbody>
<tr><td style="width:44%"><i>python manage.py test tests</i></td><td>Ejecuta los {total} casos.</td></tr>
<tr><td><i>... --testrunner tests.runner.RunnerConRegistro</i></td><td>Además guarda el resultado de cada caso en JSON.</td></tr>
<tr><td><i>coverage run --source=apps manage.py test tests</i></td><td>Mide la cobertura.</td></tr>
<tr><td><i>python docs/pruebas/evidencias.py URL ids.json carpeta fase</i></td><td>Escenarios en el navegador y capturas.</td></tr>
<tr><td><i>python docs/pruebas/generar_informe.py</i></td><td>Genera este informe desde los resultados.</td></tr>
</tbody></table>
<p>Archivos en <i>docs/pruebas/</i>: salidas completas de ambos ciclos, resultados en JSON, informe de cobertura y las {len(list((AQUI / 'evidencias').glob('*.png')))} capturas en <i>evidencias/</i>. Las pruebas están en <i>tests/</i> (archivos test_matriz_*.py, test_datos_reales.py y las de los sprints anteriores).</p>
</body></html>"""

salida_html = AQUI / "informe_pruebas.html"
salida_html.write_text(contenido, encoding="utf-8")
with sync_playwright() as p:
    nav = p.chromium.launch()
    pagina = nav.new_page()
    pagina.goto(salida_html.as_uri())
    pagina.wait_for_load_state("networkidle")
    pagina.pdf(path=str(AQUI / "Informe_Plan_y_Matriz_de_Pruebas_PRETENSA.pdf"), format="A4", print_background=True,
               margin={"top": "18mm", "bottom": "18mm", "left": "15mm", "right": "15mm"}, display_header_footer=True,
               header_template="<div></div>",
               footer_template="<div style='font-size:7pt;width:100%;padding:0 15mm;color:#667;display:flex;justify-content:space-between'>"
                               "<span>Sistema PRETENSA — Plan y matriz de pruebas de software</span>"
                               "<span><span class=pageNumber></span> / <span class=totalPages></span></span></div>")
    nav.close()
print("Casos:", total, "ciclo 1 ok:", c1_ok, "ciclo 2 ok:", c2_ok, "figuras:", len(figuras))
