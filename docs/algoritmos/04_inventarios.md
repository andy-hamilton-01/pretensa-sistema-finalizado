# Algoritmo 4 — Inventarios: consumo automático, ABC, punto de reorden y stock de emergencia

**Código:** `apps/optimizacion/inventarios.py`, `apps/inventario/servicios.py`, `apps/produccion/servicios.py` (`consumo_de_corrida`, `cerrar_corrida`) · **Pruebas:** `tests/test_inventario.py`, `tests/test_reorden.py`

## 1. Saldo por movimientos y lotes

```
saldo = Σ ingresos − Σ consumos ± ajustes        (por insumo y por lote)
```

- Cada **ingreso** crea un lote (proveedor, guía, fecha, orden de compra).
- Los **consumos** se descuentan por **FIFO** (primero el lote más antiguo) y guardan la corrida que los causó → trazabilidad corrida–lote.
- Un consumo mayor que el saldo **se rechaza** y la transacción se revierte completa (la corrida no se cierra). Solo un **ajuste por conteo físico** corrige un saldo, y queda registrado con usuario y fecha.

## 2. Consumo automático al cerrar una corrida (lista de materiales)

```
ml vaciados   = piezas cortadas + remanente + observado     (≈ hileras × longitud de pista)
hormigón (m³) = ml vaciados × m³ por ml del producto
insumo i      = hormigón × consumo de i por m³ (dosificación de la familia)
acero (kg)    = ml vaciados × kg de acero por ml
```

| Familia | Cemento kg/m³ | Arena m³/m³ | Grava m³/m³ | Aditivo L/m³ | m³ por ml |
|---|---|---|---|---|---|
| Vigueta | 357 | 0,87 | 0,55 | 0 | 0,007 |
| Losa hueca | 481 | 0,96 | 0,50 | 1,0 | 18,7 ÷ (2 × 165) = 0,05667 |
| Poste | 350 | 0,98 | 0,49 | 1,0 | 17,0 ÷ (6 × 165) = 0,01717 |
| Placa | 360 | 0,95 | 0,47 | 1,0 | 9,7 ÷ (4 × 184,8) = 0,01312 |

Acero: 0,578 kg/ml en vigueta; en premoldeados es un dato pendiente (0 hasta obtenerlo).

**Ejemplo resuelto** (prueba `test_cerrar_corrida_descuenta_segun_dosificacion`): corrida de VP 2 en la pista 4, 14 hileras × 165 m = 2.310 ml vaciados → 16,17 m³.

| Insumo | Cálculo | Consumo |
|---|---|---|
| Cemento | 16,17 × 357 | 5.772,69 kg |
| Arena | 16,17 × 0,87 | 14,07 m³ |
| Grava | 16,17 × 0,55 | 8,89 m³ |
| Acero | 2.310 × 0,578 | 1.335,18 kg |

## 3. Clasificación ABC (Chapman, 2006)

Se ordenan los insumos por **valor anual de consumo** (consumo × precio). Un insumo es **A** si el acumulado *antes* de sumarlo es menor que 80 %, **B** si es menor que 95 % y **C** en otro caso; sin precio, **C**. Se usa el consumo registrado de los últimos 365 días; mientras no exista, el estimado de 2025 (Tabla 4.5).

| Insumo | Consumo 2025 | Precio | Valor (Bs) | % | % acumulado | Clase |
|---|---|---|---|---|---|---|
| Cemento | 2.768.535 kg | 1,93 | 5.343.273 | 42,4 | 42,4 | A |
| Acero | 445.329 kg | 11,94 | 5.317.228 | 42,1 | 84,5 | A |
| Arena | 6.547 m³ | 208,50 | 1.365.050 | 10,8 | 95,3 | B |
| Grava | 3.916 m³ | 150,80 | 590.533 | 4,7 | 100,0 | C |
| Aditivo | 1.933 L | sin dato | — | — | — | C |

## 4. Punto de reorden y stock de seguridad (Ballou, 2004; Chapman, 2006)

```
ROP = d̄ · L + SS
SS  = z · σd · √L                         (plazo constante)
SS  = z · √(L · σd² + d̄² · σL²)           (si se conoce la variabilidad del plazo)
```

- **d̄, σd:** media y desviación del consumo diario de los últimos 90 días (incluye los días sin consumo desde el primer consumo registrado).
- **L, σL:** media y desviación del plazo de reposición = fecha de recepción − fecha de pedido de las **órdenes de compra recibidas**. Hoy ese dato no existe en la empresa: el sistema **empieza a generarlo**; mientras tanto usa un plazo supuesto editable por insumo.
- **z:** inversa de la normal estándar para el nivel de servicio (95 % → 1,645).
- Alerta cuando el saldo ≤ ROP.

**Ejemplo resuelto** (prueba `test_plazo_constante`): consumos diarios de cemento 9.000, 13.000, 9.000 y 13.000 kg → d̄ = 11.000 kg/día, σd = 2.000 kg; L = 4 días; 95 %.

```
SS  = 1,645 × 2.000 × √4 = 6.579,4 kg
ROP = 11.000 × 4 + 6.579,4 = 50.579,4 kg   (≈ 1,8 camiones de 27.500 kg)
```

Con plazos observados de 2, 4 y 6 días (L = 4, σL² = 8/3) y 90 %: SS = 1,2816 × √(4 × 2.000² + 11.000² × 8/3) ≈ 23.584 kg (prueba `test_plazo_variable`).

## 5. Producto terminado y stock de emergencia

- Saldo por **producto × longitud × ubicación** (filas F1 a F6 del patio). Entradas automáticas al cerrar la corrida; salidas al registrar el despacho. Las piezas de relleno cortadas en otra corrida de vigueta entran como el producto que corresponde a su longitud (p. ej. 2,50 m → VP 1).
- **Disponible** = saldo − lo reservado por pedidos que se atienden de stock y aún no se despachan.
- **Stock de emergencia de vigueta** (una camada = 14 piezas):

  ```
  3,5 m ≤ longitud ≤ 5,0 m  → 10 camadas = 140 piezas
  longitud > 5,0 m          →  5 camadas =  70 piezas
  ```

  Alerta cuando el disponible ≤ ese nivel; el programa de producción puede incluir la reposición automáticamente.
- El **esquema del patio** reemplaza la imagen que hoy circula por mensajería, con el saldo real de cada ubicación.
