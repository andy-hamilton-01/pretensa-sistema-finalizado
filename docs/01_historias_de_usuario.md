# Historias de usuario

Formato: *Como* ‹rol› *quiero* ‹función› *para* ‹beneficio›. Cada historia tiene criterios de aceptación verificables (Dado / Cuando / Entonces), su prioridad en el backlog (MoSCoW) y el sprint en que se implementó. Las necesidades de origen son las de la Tabla 4.8 del proyecto; las historias HU-24 a HU-31 (sprint 5) alinean el sistema con la propuesta del Capítulo V (versión 52).

Alcance que se mantiene: el sistema no reemplaza a Odoo 9.0 (código SO); la cotización, la venta, la facturación, el mantenimiento y la EPS quedan fuera; la calidad se registra solo como dato (ensayo de transferencia) y alerta; no se guardan nombres de clientes (CLI-xxxx) ni de personas (roles por cargo).

## Área comercial

| ID | Historia | Prioridad | Sprint |
|---|---|---|---|
| HU-01 | Como **área comercial** quiero registrar el pedido ya confirmado en Odoo con su código SO, cliente, líneas y fecha solicitada, para que el pedido conserve su identidad hasta el despacho. | Must | 2 |
| HU-02 | Como **área comercial** quiero que el sistema calcule la fecha que puedo comprometer verificando existencias y capacidad, para no prometer plazos imposibles. | Must | 3 |
| HU-03 | Como **área comercial** quiero consultar la ocupación de pistas y el saldo disponible de viguetas por longitud, para responder al cliente al momento. | Should | 3 |
| HU-04 | Como **área comercial** quiero ver el estado de cada pedido y cuáles están atrasados, para avisar al cliente antes de que reclame. | Must | 2 |

**Criterios HU-02 (regla de la fecha comprometida, apartado 5.2.1.5 b), en días hábiles de lunes a sábado:**
1. *Dado* un pedido de vigueta con existencia de todas sus longitudes, *entonces* la fecha es el día hábil siguiente y el pedido pasa de Confirmado a Reservado.
2. *Dado* un pedido de vigueta sin existencia de alguna longitud, *entonces* la fecha es el día hábil siguiente al corte de la próxima corrida programada del mismo tipo (o de la primera ventana libre de la viguetera).
3. *Dado* un premoldeado, *entonces* la fecha es el primer día con pista y extrusora libres y materia prima cubierta, más 1 día hábil de curado, ensayo y corte y 2 días hábiles de margen (parámetros editables); si la materia prima no está cubierta, el vaciado se corre a la próxima entrega esperada.
4. *Si* la fecha resultante supera la solicitada, la pantalla avisa «Informe la fecha al cliente antes de aceptar».

## Gerencia de Producción y Logística

| ID | Historia | Prioridad | Sprint |
|---|---|---|---|
| HU-05 | Como **gerencia** quiero generar el programa de producción a partir de los pedidos pendientes, con el patrón de corte de cada corrida, para dejar de secuenciar por orden de llegada. | Must | 3 |
| HU-06 | Como **gerencia** quiero comparar la regla EDD con la de agrupamiento por familia y molde (cambios evitados frente a atraso), para decidir con datos. | Must | 3 |
| HU-07 | Como **gerencia** quiero aprobar el programa, para que los encargados de pista trabajen con un programa oficial. | Must | 3 |
| HU-08 | Como **gerencia** quiero registrar órdenes de compra con su fecha de pedido, para obtener el plazo real de reposición. | Must | 2 |
| HU-09 | Como **gerencia** quiero un tablero con remanente, cambios, cumplimiento, existencias, calidad y pérdidas valorizadas, para controlar la eficiencia operativa. | Must | 4 |

**Criterios HU-06:** la propuesta muestra para cada regla los cambios de máquina y de molde, las horas de preparación, las corridas atrasadas y el atraso total, y el balance entre ambas.

## Laboratorio

| ID | Historia | Prioridad | Sprint |
|---|---|---|---|
| HU-10 | Como **laboratorio** quiero registrar las piezas cortadas y el remanente en el momento del corte, para eliminar el cuaderno y la transcripción a Excel. | Must | 2 |
| HU-11 | Como **laboratorio** quiero registrar los ensayos de 24 h, 7 y 28 días ligados a la corrida, para cerrar la trazabilidad corrida–lote–ensayo. | Must | 2 |
| HU-12 | Como **laboratorio** quiero que el sistema marque los ensayos bajo el mínimo de la norma, para actuar a tiempo. | Should | 4 |

**Criterios HU-10:** *cuando* cierro una corrida, *entonces* se descuenta la materia prima según la dosificación (FIFO por lote), las piezas entran al patio en la ubicación indicada y, con el ensayo de transferencia conforme, los pedidos asignados pasan a «En patio». Si falta materia prima o el ensayo no alcanza la resistencia para destensar, no se guarda nada. Por hilera, piezas + remanente + observado no pueden superar la pista en más de 0,01 m.

## Almacén y recepción

| ID | Historia | Prioridad | Sprint |
|---|---|---|---|
| HU-13 | Como **almacén** quiero registrar cada ingreso con proveedor, guía, cantidad y lote, y vincularlo a su orden de compra, para conocer el saldo y el plazo real. | Must | 2 |
| HU-14 | Como **almacén** quiero registrar conteos físicos y ajustes, para corregir el saldo con respaldo. | Must | 2 |
| HU-15 | Como **almacén** quiero una alerta cuando un insumo llega a su punto de reorden, para pedir antes de quedarme sin material. | Must | 3 |

## Encargado de pista

| ID | Historia | Prioridad | Sprint |
|---|---|---|---|
| HU-16 | Como **encargado de pista** quiero ver el programa del día con el patrón de corte de cada pista, para saber qué vaciar y cómo cortar. | Must | 3 |
| HU-17 | Como **encargado de pista** quiero registrar el inicio y fin del vaciado y cronometrar cada cambio de máquina o de molde, para medir el tiempo estándar. | Should | 3 |

## Despacho

| ID | Historia | Prioridad | Sprint |
|---|---|---|---|
| HU-18 | Como **despacho** quiero registrar lo que sale por pedido con la fecha real, para descontar el patio y medir el cumplimiento. | Must | 2 |

**Criterios HU-18:** solo se despacha un pedido «Reservado»; no se puede despachar más de lo pendiente ni más de lo que hay en el patio; si la fecha real supera la comprometida, el pedido queda marcado «Atrasado».

## Consulta (Gerencia General) y Administrador

| ID | Historia | Prioridad | Sprint |
|---|---|---|---|
| HU-19 | Como **Gerencia General** quiero ver el tablero y los reportes sin poder modificar nada. | Should | 4 |
| HU-20 | Como **administrador** quiero gestionar usuarios, roles, catálogos y parámetros, y ver la auditoría de quién hizo qué. | Must | 1 |
| HU-21 | Como **usuario** quiero ingresar con mi usuario y ver solo las opciones de mi rol. | Must | 1 |
| HU-22 | Como **gerencia o laboratorio** quiero consultar la trazabilidad de un pedido (corridas → lotes → ensayos) y exportarla en PDF, para responder ante una no conformidad (ISO 9001). | Must | 4 |
| HU-23 | Como **gerencia** quiero el parte diario, el programa, el kárdex y el estado de pedidos en PDF/Excel. | Must | 4 |

## Capítulo V (versión 52): procedimientos propuestos — sprint 5

| ID | Historia | Prioridad | Sprint |
|---|---|---|---|
| HU-24 | Como **área comercial** quiero recibir cada día las alertas de riesgo de mis pedidos y registrar cada cambio de fecha comprometida con su motivo, para avisar al cliente antes de que llame y conocer la causa de los atrasos. | Must | 5 |
| HU-25 | Como **gerencia** quiero el pronóstico de la vigueta por descomposición y su señal de rastreo, para saber cuándo revisar el nivel del pronóstico. | Must | 5 |
| HU-26 | Como **gerencia** quiero el programa maestro con la capacidad vigente de cada recurso y el requerimiento de materiales, para comprometer fechas sin superar la capacidad. | Must | 5 |
| HU-27 | Como **gerencia** quiero programar cada quincena agrupando por máquina y molde, adelantando con motivo los pedidos que no admiten espera, para reducir los cambios sin incumplir plazos. | Must | 5 |
| HU-28 | Como **encargado de pista** quiero el aviso del cambio un día antes y una lista de verificación previa al montaje, para cambiar con el método estandarizado y medir su duración. | Should | 5 |
| HU-29 | Como **gerencia** quiero que el programa complete cada corrida con la regla de combinación de longitudes, para llevar el remanente al mínimo técnico sin alterar la mezcla del stock. | Must | 5 |
| HU-30 | Como **almacén y gerencia** quiero el punto de reorden y el lote de cemento y acero con el plazo por tres puntos y el consumo programado, y el punto de reorden de cada longitud de vigueta, para pedir a tiempo. | Must | 5 |
| HU-31 | Como **gerencia** quiero un tablero con los 13 indicadores de la Tabla 5.14, su semáforo y su evolución, y que cada área vea los suyos, para seguir la mejora cada mes. | Must | 5 |

**Criterios HU-04 (ciclo de estados, Cuadro 5.3):** Confirmado (comercial) → Programado (gerencia) → En producción (pista) → En patio (cierre con ensayo de transferencia conforme; pista y laboratorio) → Reservado (comercial aparta piezas y ubicación) → Despachado (despacho). Cada cambio queda en el historial con fecha, hora y usuario. Los pedidos guardados como «Producido» migran a «En patio».

**Criterios HU-24:** las alertas se emiten en tres casos: requerimiento de materiales de la corrida no cubierto, corrida no iniciada en la fecha prevista y ensayo de transferencia bajo la resistencia para destensar. Un cambio de fecha sin motivo de la lista cerrada, o con «Otro» sin descripción, se rechaza.

**Criterios HU-25:** nivel = venta media del año base (63.965 ml); índice suavizado = promedio del mes y sus vecinos, normalizado a 12; pronóstico de 15 meses (Tabla 5.2). Señal de rastreo = Σ errores / MAD acumulados desde el año base; fuera de ±4, aviso «revise el nivel del pronóstico» (septiembre de 2026: −4,09). Stock de seguridad de la vigueta = 1,65 × RMSE del promedio móvil de dos meses ≈ 20.100 ml.

**Criterios HU-26:** corridas de vigueta = ⌈pronóstico / 2.272,75 ml⌉; 11 corridas de premoldeado reservadas que se reemplazan por los pedidos; utilización por recurso (Tabla 5.3: 444 corridas, 37,9/14,1/22,3 %); la capacidad es un parámetro con vigencia (planta, viguetera, extrusora) y un mes que la supera se marca «sin capacidad»; explosión de materiales (Tabla 5.4: 2.647,1 t de cemento).

**Criterios HU-27:** ventana de 14 días que empieza en lunes (parámetro); Tabla 5.5: semanal 67/59, quincenal 55/47, mensual 33/32; el programa se aprueba al menos un día antes de su primera corrida.

**Criterios HU-29:** Tabla 5.8 (corrida n.º 130): alargar la pieza de 4,80 a 5,20 m, remanente 2,10 → 1,70 m, 5,60 m recuperados; solo longitudes con más de 500 piezas en el año base y tope anual del 5 % por longitud; en premoldeados no se modifican las medidas del pedido. El optimizador Gilmore–Gomory queda como herramienta de comparación.

**Criterios HU-30:** L = (a + 4m + b)/6 y σL = (b − a)/6 mientras haya menos de N órdenes recibidas; SS = 1,65·d·σL; ROP = d·L + SS con d = consumo programado; EOQ = √(2DS/H) limitado por el almacén (Tablas 5.11 y 5.12: cemento SS 9.729, ROP 24.471, máximo 37.389 kg; acero 1.572, 3.953 y 8.639 kg).

**Criterios HU-31:** semáforo verde (cumple), amarillo (a menos del 10 % de la meta) y rojo; los indicadores de alerta (señal de rastreo, cobertura) en rojo apenas salen de su límite; evolución de 12 meses y reporte mensual en Excel; la vista anterior queda como pestaña «Línea base 2025».
