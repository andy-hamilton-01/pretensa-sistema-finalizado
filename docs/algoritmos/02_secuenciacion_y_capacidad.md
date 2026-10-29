# Algoritmo 2 — Programación, secuenciación y promesa de entrega

**Código:** `apps/optimizacion/secuenciacion.py`, `apps/produccion/servicios.py` (`generar_propuesta`, `estado_planta`), `apps/pedidos/servicios.py` (`promesa_entrega`) · **Pruebas:** `tests/test_pedidos.py`, `tests/test_cambios.py`, `tests/test_flujo.py`

## 1. Recursos y restricciones

| Recurso | Capacidad | Origen |
|---|---|---|
| 7 pistas | 1 corrida por pista y día (ciclo de ~24 h: vaciado, curado, destensado y corte) | Brief |
| Viguetera (VP, pistas 1–6) | 3 corridas por día | Máximo observado en 2025 |
| Extrusora (LH, PM, LAM, COR; pistas 1–3 y 7) | 2 corridas por día | Máximo observado en 2025 |
| Cambio de máquina en una pista | 1,5 h | Gerencia (sin cronometrar) |
| Cambio de molde de la extrusora | 0,5 h (0 dentro de una pista combinada) | Gerencia (sin cronometrar) |

Las pistas que admite cada familia y el orden de preferencia son datos del catálogo (VP: 5, 6, 4, 3, 2, 1; LAM: 7, 1, 2, 3; LH/PM/COR: 1, 2, 3).

## 2. Simulador de capacidad

Para una **secuencia** de corridas, el simulador asigna cada una, en orden, al **primer día** en que su máquina no ha llegado al máximo y hay una **pista libre permitida**. Entre las pistas libres prefiere la que tenía la **misma máquina** el día anterior (evita el cambio de máquina). La secuencia de cada máquina no retrocede en el tiempo. Para cada asignación calcula:

```
fecha disponible = fecha de vaciado + 1 día (ciclo de la pista)
atraso (días)    = max(0, fecha disponible − fecha comprometida)
cambio de máquina: la pista tenía la otra máquina           → +1,5 h
cambio de molde:   la extrusora tenía otro molde montado    → +0,5 h
```

## 3. Las dos reglas que se comparan (método dialéctico)

Agrupar por familia y molde ahorra cambios, pero retener un pedido para agruparlo puede atrasarlo. El sistema **no oculta esa contradicción**: programa con las dos reglas y muestra el balance.

1. **EDD** (*Earliest Due Date*): ordena por fecha comprometida.
2. **EDD con agrupamiento:** parte del orden EDD; cada vez que la extrusora termina con un molde, prueba adelantar la siguiente corrida **del mismo molde**. La acepta **solo si** con ello no aumentan ni las corridas atrasadas ni el atraso total (se usa la holgura disponible).

La propuesta muestra, para cada regla: cambios de máquina y de molde, horas de preparación, corridas atrasadas y atraso total; y el **balance**: cambios evitados, horas ahorradas y atraso adicional. Gerencia elige la regla, guarda el programa como borrador y lo aprueba.

### Ejemplo resuelto
Extrusora con el molde A montado, 1 corrida por día desde el 02/11. Cuatro corridas con fecha comprometida: A (10/11), B (11/11), A (12/11), B (13/11).

| Regla | Secuencia | Cambios de molde | Horas | Atrasadas |
|---|---|---|---|---|
| EDD | A B A B | 3 | 1,5 h | 0 |
| EDD con agrupamiento | A A B B | 1 | 0,5 h | 0 |

Hay holgura de sobra (la última corrida termina el 06/11 y se comprometió el 13/11), así que agrupar ahorra 2 cambios sin atrasar a nadie. Si las fechas fueran ajustadas, la regla rechazaría el adelanto (prueba `test_secuenciacion_agrupa_sin_atrasar`).

## 4. Generación del programa

1. Toma la **demanda pendiente**: líneas de pedidos no despachados, que no se atienden de stock y que aún no tienen corrida.
2. Opcional: agrega la **reposición de viguetas** cuyas longitudes están bajo el stock de emergencia (hasta 2 veces ese nivel, parámetro editable).
3. Por cada producto resuelve el **corte** (algoritmo 1) y asigna las piezas de cada corrida a las líneas por fecha comprometida; la fecha comprometida de la corrida es la más temprana de las líneas que atiende.
4. Lee el **estado de la planta** (última máquina en cada pista, último molde de la extrusora, pistas ya ocupadas) y simula ambas reglas.
5. Al guardar, crea las corridas programadas con su patrón y pasa los pedidos a **Programado**.

## 5. Promesa de entrega (ATP)

Se calcula al registrar el pedido, **antes** de comprometer una fecha:

- **Vigueta con saldo disponible** (saldo del patio − lo reservado por otros pedidos) de esa longitud: se atiende de stock en el plazo comercial (24 h).
- **Sin saldo, o premoldeado:** se estima el número de corridas necesarias

  ```
  corridas = ⌈ Σᵢ ⌈dᵢ/h⌉ · (lᵢ + ancho de corte) / U ⌉
  ```

  y se buscan las primeras ventanas libres de pista + máquina **después de reservar la capacidad** de los pedidos ya comprometidos y aún no programados (en orden EDD). La fecha comprometida es la de la última corrida necesaria más un día.

El área comercial puede comprometer una fecha **posterior** a la factible, nunca una anterior.

### Ejemplos resueltos (pruebas automáticas)
| Situación | Resultado |
|---|---|
| Pedido de 40 losas LH 16/60 de 4,33 m (20 posiciones × 4,33 = 86,6 m → 1 corrida), planta libre | vaciado mañana, **fecha = pasado mañana** |
| Igual, pero las pistas 1 a 3 están ocupadas los próximos 3 días | primera ventana el día 4 → **fecha = día 5** |
| 222 piezas de 4,33 m (111 posiciones → 3 corridas), extrusora de 2 corridas/día | 2 corridas el día 1 y 1 el día 2 → **fecha = día 3** |
| Tres pedidos de 1 corrida cada uno, registrados uno tras otro | día 2, día 2 y **día 3**: el tercero ya no cabe el día 1 |
| 100 viguetas VP 2 de 4,30 m con 140 en el patio | **24 h**, de stock |
