# Algoritmo 3 — Cambios de máquina y de molde: reales, mínimos y evitables

**Código:** `apps/optimizacion/cambios.py` · **Pantalla:** Producción → Cambios de máquina y molde · **Pruebas:** `tests/test_cambios.py`

Reproduce el procedimiento del **Apéndice 3** del proyecto.

## 1. Cambios reales
1. **Máquina:** se ordenan cronológicamente (fecha y orden de registro) las corridas de **cada pista** y se cuenta un cambio cada vez que dos corridas consecutivas usan máquinas distintas (viguetera ↔ extrusora).
2. **Molde:** se ordenan todas las corridas de la **extrusora** y se cuenta un cambio cada vez que dos consecutivas usan productos distintos, considerando cada espesor de losa como un molde propio. **No** se cuentan los cambios entre las dos mitades de una **pista combinada**, que se hacen sin detener la pista.

## 2. Cambios mínimos (cota de referencia)
Se supone que, **dentro de cada mes**, las corridas de una misma máquina (o molde) se agrupan. Si en un mes hay *k* grupos distintos:

```
mínimo del mes = (k − 1) + [1 si el grupo que abre el mes ≠ el que cerró el mes anterior]
```

El orden de los grupos se elige por **programación dinámica**: el estado es el grupo con que termina cada mes, de modo que lo que cierra un mes coincida, si se puede, con lo que abre el siguiente.

```
DP[mes][fin] = min sobre (inicio, fin_previo) de  DP[mes−1][fin_previo] + (k − 1) + [inicio ≠ fin_previo]
               con inicio ≠ fin cuando k > 1
```

Cambios evitables = reales − mínimos. Horas evitables = evitables × duración (1,5 h máquina; 0,5 h molde).

## 3. Ejemplo resuelto
Pista 1: enero V, E, V, E; febrero E, V (V = viguetera, E = extrusora).

- **Reales:** V→E, E→V, V→E, (E→E no cuenta), E→V = **4**.
- **Mínimo:** enero {V, E} → 1 cambio, terminando en E; febrero {E, V} empieza con E (no cambia respecto de enero) → 1. Total **2**. Evitables 2 = 3 h.

## 4. Resultado con el registro 2025 (prueba de aceptación)

| Recurso | Corridas | Reales | Mínimos | Evitables | Horas evitables |
|---|---|---|---|---|---|
| Pista 1 | 78 | 34 | 11 | 23 | 34,5 |
| Pista 2 | 56 | 22 | 9 | 13 | 19,5 |
| Pista 3 | 78 | 10 | 6 | 4 | 6,0 |
| Pista 4 | 88 | 17 | 7 | 10 | 15,0 |
| Pistas 5, 6 y 7 | 168 | 0 | 0 | 0 | 0,0 |
| **Cambios de máquina** | 468 | **83** | **33** | 50 | 75,0 |
| **Cambios de molde** (sin 13 pistas combinadas) | 129 | **76** | **32** | 44 | 22,0 |
| **Total** | | 159 | 65 | 94 | **97,0** |

Valorizadas con la cuadrilla de 3 operarios a 24,88 Bs/h: 97 h × 74,64 Bs/h ≈ **7.240 Bs/año** (Tabla 1.1: 7.239 Bs).

`python manage.py importar_produccion_2025` imprime estas cifras y `tests/test_cambios.py::AceptacionExcel2025Test` las verifica.

## 5. Tiempo estándar del cambio
La pantalla permite al encargado de pista **cronometrar** cada cambio (inicio y fin, sentido). Con las observaciones acumuladas muestra la media y la desviación, base del tiempo estándar y del número de observaciones necesario (Niebel y Freivalds, 2014). Hasta entonces se usan los 1,5 h y 0,5 h que declara la Gerencia.
