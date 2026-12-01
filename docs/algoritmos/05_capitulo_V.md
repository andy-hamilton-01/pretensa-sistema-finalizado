# Procedimientos del Capítulo V (versión 52)

Cada procedimiento está implementado como un algoritmo puro (sin Django) y se verifica con los valores publicados en el Capítulo V (pruebas «oráculo»). Los días hábiles son de lunes a sábado (313 al año).

## 1. Pronóstico de la vigueta (5.2.1.1 a) — `optimizacion/pronostico.py`
- Nivel N = venta media mensual del año base (2025: **63.965 ml**).
- Índice Iₘ = venta del mes / N; suavizado Sₘ = (Iₘ₋₁ + Iₘ + Iₘ₊₁)/3, circular, normalizado a 12; pronóstico Fₘ = N·Sₘ, 15 meses.
- Oráculo Tabla 5.2: enero 1,244 → 79.602 ml; julio 0,802; septiembre 0,804 → 51.446; total 2026 767.583 ml; error de ajuste 10,3 %.
- Señal de rastreo TS = Σ errores / MAD, acumulada desde el año base (sus errores de ajuste suman cero). Con la venta real de septiembre de 2026 (≈ 18.200 ml): error −33.246 ml, **TS = −4,09**, fuera de ±4 → aviso «revise el nivel del pronóstico».
- Stock de seguridad de la vigueta = 1,65 × RMSE del promedio móvil de dos meses (abril–diciembre 2025: MAD 10.799, RMSE 12.180, TS 0,28) ≈ **20.100 ml** (parámetro).

## 2. Programa maestro y materiales (5.2.1.1 b–c) — `optimizacion/maestro.py`
- Corridas de vigueta = ⌈(pronóstico + ajuste del SS) / 2.272,75 ml⌉; 11 corridas de premoldeado por mes (se reemplazan por los pedidos).
- Utilización = corridas / (días hábiles × corridas por día) para la viguetera, la extrusora y las 7 pistas; límite de planta opcional.
- La capacidad es la entidad `CapacidadPlanta` con vigencia; un mes que la supera se marca «sin capacidad».
- Oráculo Tabla 5.3: 444 corridas en 390 días; 37,9 / 14,1 / 22,3 %. Con 1 corrida por día de planta los 15 meses quedan sin capacidad (enero: 47 > 27).
- Explosión: hormigón = corridas × 16,7 m³; cemento 357 kg, arena 0,87 m³ y grava 0,55 m³ por m³; acero 0,578 kg/ml. Oráculo Tabla 5.4: **2.647,1 t de cemento**, 7.415 m³, 583,3 t de acero.

## 3. Regla de secuenciación quincenal (5.2.1.2) — `optimizacion/secuenciacion.py`, `cambios.py`
Pasos implementados: (1) entran los premoldeados con fecha dentro de la ventana de 14 días (parámetro) y la reposición de vigueta; (2) preferencia por la pista con la máquina montada; (3) grupos por máquina y molde; (4) grupos ordenados por la fecha más temprana, el molde montado primero y el grupo que inicia la quincena siguiente al final cuando no atrasa; (5) un pedido que no admite espera se adelanta y la excepción se registra con su motivo; (6) el programa se aprueba al menos un día antes.
Las ventanas empiezan en lunes (semana ISO). Oráculo Tabla 5.5 con el registro 2025: semanal **67/59**, quincenal **55/47**, mensual **33/32**; espera máxima 6, 12 y 26 días hábiles.

## 4. Regla de combinación de longitudes (5.2.1.3) — `optimizacion/regla_corte.py`
`ajuste_por_regla()` completa la asignación de la gerencia: longitud útil = pista − mínimo técnico (1,70 vigueta y placa; 3,75 losa; 5,67 poste; 6,50 cordón); si el sobrante admite una pieza de stock + 1,5 cm de corte se agrega; si no, se alarga una pieza de stock a la longitud de catálogo que absorbe el sobrante. Solo longitudes con más de 500 piezas en el año base y tope anual del 5 % por longitud (`PiezaCorrida.ajuste_regla`). En premoldeados solo se agregan medidas estándar con demanda o existencia baja.
Oráculo Tabla 5.8 (corrida n.º 130): alargar 4,80 → 5,20 m; remanente 2,10 → 1,70 m; **5,60 m recuperados**. Sobre todas las corridas de 2025 la vigueta recupera el 96,6 % de su evitable y el total el 82,5 % (la Tabla 5.9, con una muestra de 211 corridas, publica 99,1 % y 83,8 %).

## 5. Inventario (5.2.1.4) — `optimizacion/inventarios.py`
- Plazo por tres puntos: L = (a + 4m + b)/6, σL = (b − a)/6 mientras haya menos de N órdenes recibidas (parámetro, 10); después, el plazo real.
- SS = 1,65·d·σL; ROP = d·L + SS con d = consumo de las corridas programadas (o la demanda media si no hay programa); EOQ = √(2DS/H), S = 100 Bs, H = 15 %/año; el lote fijado por la gerencia o limitado por el almacén.
- Oráculos Tabla 5.11/5.12 (±1 kg por el redondeo publicado): cemento SS 9.729, ROP 24.471, máximo 37.389 kg (lote 27.660); acero 1.572, 3.953 y 8.639 kg; sensibilidad m = 2 y 3: 30.368 / 36.265 y 4.906 / 5.859 kg.
- Política por clase (Cuadro 5.2): A continua con ROP y lote; B continua con el umbral de la gerencia (arena 60 m³); C semanal (grava 60 m³).
- Vigueta: el SS de 20.100 ml se reparte entre las longitudes según sus ventas; ROP por longitud = demanda de 2 días hábiles + su parte del SS.

## 6. Fecha comprometida y estados (5.2.1.5) — `pedidos/servicios.py`
Reglas 1 a 4 y ciclo de estados en `docs/01_historias_de_usuario.md` (HU-02, HU-04, HU-24).

## 7. Tablero (5.2.1.6) — `reportes/tablero.py`
13 indicadores de la Tabla 5.14; semáforo verde (cumple), amarillo (a menos del 10 % de la meta), rojo (resto); los de alerta (señal de rastreo, cobertura) en rojo apenas salen de su límite; el de control (utilización de la viguetera) sin meta.
