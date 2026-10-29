# Historias de usuario

Formato: *Como* ‹rol› *quiero* ‹función› *para* ‹beneficio›. Cada historia tiene criterios de aceptación verificables (Dado / Cuando / Entonces), su prioridad en el backlog (MoSCoW) y el sprint en que se implementó. Las necesidades de origen son las de la Tabla 4.8 del proyecto.

## Área comercial

| ID | Historia | Prioridad | Sprint |
|---|---|---|---|
| HU-01 | Como **área comercial** quiero registrar el pedido ya confirmado en Odoo con su código SO, cliente, líneas y fecha solicitada, para que el pedido conserve su identidad hasta el despacho. | Must | 2 |
| HU-02 | Como **área comercial** quiero que el sistema calcule la fecha que puedo comprometer verificando existencias y capacidad, para no prometer plazos imposibles. | Must | 3 |
| HU-03 | Como **área comercial** quiero consultar la ocupación de pistas y el saldo disponible de viguetas por longitud, para responder al cliente al momento. | Should | 3 |
| HU-04 | Como **área comercial** quiero ver el estado de cada pedido y cuáles están atrasados, para avisar al cliente antes de que reclame. | Must | 2 |

**Criterios HU-02:** *Dado* un pedido de losa de 1 corrida y las pistas 1–3 ocupadas los próximos 3 días, *cuando* calculo la promesa, *entonces* la fecha es el día 5 y no puedo comprometer una anterior. *Dado* un pedido de vigueta con saldo disponible suficiente, *entonces* la promesa es 24 h y la línea queda marcada «de stock».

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

**Criterios HU-10:** *cuando* cierro una corrida, *entonces* se descuenta la materia prima según la dosificación (FIFO por lote), las piezas entran al patio en la ubicación indicada y los pedidos asignados pasan a «Producido». Si falta materia prima, no se guarda nada.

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

**Criterios HU-18:** no se puede despachar más de lo pendiente ni más de lo que hay en el patio; si la fecha real supera la comprometida, el pedido queda marcado «Atrasado».

## Consulta (Gerencia General) y Administrador

| ID | Historia | Prioridad | Sprint |
|---|---|---|---|
| HU-19 | Como **Gerencia General** quiero ver el tablero y los reportes sin poder modificar nada. | Should | 4 |
| HU-20 | Como **administrador** quiero gestionar usuarios, roles, catálogos y parámetros, y ver la auditoría de quién hizo qué. | Must | 1 |
| HU-21 | Como **usuario** quiero ingresar con mi usuario y ver solo las opciones de mi rol. | Must | 1 |
| HU-22 | Como **gerencia o laboratorio** quiero consultar la trazabilidad de un pedido (corridas → lotes → ensayos) y exportarla en PDF, para responder ante una no conformidad (ISO 9001). | Must | 4 |
| HU-23 | Como **gerencia** quiero el parte diario, el programa, el kárdex y el estado de pedidos en PDF/Excel. | Must | 4 |
