# Algoritmo 1 — Combinación de longitudes por corrida (corte unidimensional)

**Código:** `apps/optimizacion/corte.py` · **Pantalla:** Producción → Optimizador de corte · **Pruebas:** `tests/test_corte.py`

## 1. El problema en la planta

Cada corrida vacía una pista de 165 m (184,8 m en la pista 7) con varias hileras. Después del curado, cada hilera se corta en piezas con las longitudes que pidió el cliente. Lo que no se convierte en pieza vendible es el **remanente de corte**: en 2025 fueron 11.300,9 m, el 1,34 % de lo producido. Una parte es técnica (inicio y fin de pista, ancho de los cortes, muestras de laboratorio) y otra depende de **cómo se combinan las longitudes**; esta última es la que el algoritmo reduce. Es el problema de corte unidimensional (Gilmore y Gomory, 1961).

## 2. Por qué una corrida equivale a una sola barra

Todas las hileras de una corrida se cortan con **el mismo patrón**. Si el patrón lleva *a* piezas de longitud *l* por hilera y la corrida tiene *h* hileras, salen *a·h* piezas. Por eso:

- una corrida se modela como **una barra** de longitud útil *U*;
- la demanda se expresa en **posiciones por hilera**: `nᵢ = ⌈dᵢ / h⌉`, donde *dᵢ* son las piezas pedidas de la longitud *i*;
- las piezas que sobran por el redondeo (`nᵢ·h − dᵢ`) van a stock.

## 3. Longitud útil, remanente y fracción evitable

```
U = L_pista − mínimo técnico − muestra de laboratorio
cada pieza ocupa  lᵢ + ancho de corte
remanente por hilera = L_pista − Σ lᵢ·aᵢ
remanente evitable   = remanente − mínimo técnico   (nunca negativo)
```

El **mínimo técnico** de cada familia es el percentil 5 del remanente por hilera de 2025 (Tabla 4.3): VP 1,60 m · LH 4,00 m · LAM 1,70 m · PM 5,67 m · COR 4,50 m. Mientras no se midan en planta, el ancho de corte y la muestra valen 0 porque ya están dentro de ese mínimo (parámetros editables).

## 4. Métodos

### 4.1 Heurísticas FFD y BFD (respaldo, sin solver)
Se ordenan las piezas de mayor a menor. **FFD** (*First Fit Decreasing*) coloca cada pieza en la primera corrida donde cabe; **BFD** (*Best Fit Decreasing*), en la que deja menos sobrante. Si ninguna sirve se abre otra corrida.

### 4.2 Gilmore–Gomory (generación de columnas) con PuLP + CBC
Un **patrón** *p* es un vector *a_ip* (posiciones por hilera de cada longitud) que cabe en *U*. Se resuelve:

```
Maestro:      min Σₚ yₚ                       (número de corridas)
              s. a.  Σₚ a_ip · yₚ ≥ nᵢ    ∀ i
                     yₚ ≥ 0

Subproblema:  max Σᵢ πᵢ · aᵢ                  (πᵢ = precio dual de la longitud i)
              s. a.  Σᵢ (lᵢ + ancho de corte) · aᵢ ≤ U
                     0 ≤ aᵢ ≤ nᵢ, enteros       (mochila acotada)
```

1. Se parte de patrones simples (homogéneos y los de FFD).
2. Se resuelve el maestro lineal y se leen los duales πᵢ.
3. Si el subproblema encuentra un patrón con Σπᵢaᵢ > 1 (costo reducido negativo), se agrega y se repite.
4. Cuando ya no hay mejora, se resuelve el maestro **en enteros** con los patrones generados (mínimo de corridas) y, con ese número de corridas, se minimiza la sobreproducción.
5. Se comparan Gilmore–Gomory, FFD y BFD y se devuelve el mejor: **el resultado nunca es peor que FFD**.

### 4.3 Relleno con longitudes de stock (opcional)
El sobrante de cada patrón se llena con longitudes de stock (por ejemplo, las del rango de VP 1: 2,50; 3,00; 3,50; 4,00 m), como hace hoy la planta. Es una **mochila no acotada** resuelta por programación dinámica en centímetros: maximiza la longitud aprovechada y, ante empate, usa menos piezas. Al programar, el sistema prefiere las longitudes de vigueta que están en stock de emergencia.

## 5. Ejemplo resuelto: pedido de producción P96 (caso real)

Losa **LH 16/60**, 2 hileras, pista de 165 m, mínimo técnico 4,00 m → **U = 161,00 m**.

| Longitud (m) | Piezas pedidas dᵢ | Posiciones por hilera nᵢ = ⌈dᵢ/2⌉ | Piezas producidas | A stock |
|---|---|---|---|---|
| 4,50 | 2 | 1 | 2 | 0 |
| 4,33 | 26 | 13 | 26 | 0 |
| 4,25 | 12 | 6 | 12 | 0 |
| 4,01 | 13 | 7 | 14 | 1 |
| 3,93 | 7 | 4 | 8 | 1 |
| 3,46 | 2 | 1 | 2 | 0 |
| 2,90 | 1 | 1 | 2 | 1 |
| **Total** | **63 (262,04 ml)** | | **66 (272,88 ml)** | **3** |

Longitud por hilera del patrón: 4,50 + 13×4,33 + 6×4,25 + 7×4,01 + 4×3,93 + 3,46 + 2,90 = **136,44 m** → cabe en una sola corrida.

| Resultado | Remanente por hilera | Remanente total | Evitable |
|---|---|---|---|
| Sin relleno (óptimo = FFD, 1 corrida) | 165 − 136,44 = **28,56 m** | 57,12 m | (28,56 − 4,00) × 2 = **49,12 m** |
| Con relleno 2,50/3,00/3,50/4,00 | sobrante útil 24,56 m → 4×4,00 + 3,50 + 2×2,50 = 24,50 m → **4,06 m** | 8,12 m | **0,12 m** |

El relleno agrega 8 piezas de 4,00 m, 2 de 3,50 m y 4 de 2,50 m a stock y reduce el remanente evitable de 49,12 m a 0,12 m.

## 6. Ejemplo donde el óptimo supera a FFD

Barra útil 10, piezas: 2 de 4 y 4 de 3 (1 hilera).

- **FFD:** corrida 1 = 4 + 4 (sobran 2); corrida 2 = 3 + 3 + 3 (sobra 1); corrida 3 = 3 (sobran 7) → **3 corridas**.
- **Gilmore–Gomory:** el patrón (4, 3, 3) usa la barra completa; dos veces → **2 corridas**, remanente 0.

Es la prueba `test_caso_donde_gilmore_gomory_gana`.

## 7. Uso en el sistema
- **Optimizador de corte:** herramienta libre para cualquier producto y pista; compara el óptimo con FFD.
- **Generar programa:** corta toda la demanda pendiente de cada producto, asigna las piezas a las líneas de pedido por fecha comprometida y guarda el patrón en cada corrida (`PiezaCorrida`). Si una corrida ocupa menos del 70 % de la hilera, la propuesta lo advierte (conviene esperar pedidos o combinar pista).
- **Cierre de la corrida:** el laboratorio registra el remanente real; el tablero compara lo real con el mínimo técnico.
