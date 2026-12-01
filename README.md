# Sistema web PRETENSA

**Gestión del proceso productivo, control de inventarios y seguimiento de pedidos**
Proyecto de grado — Ingeniería Industrial y de Sistemas, UNIVALLE La Paz
*Propuesta de gestión del proceso productivo, control de inventarios y seguimiento de pedidos para la mejora de la eficiencia operativa mediante un sistema web. Caso: Pretensa, La Paz – 2026.*

El sistema registra cada dato **una sola vez y en el punto donde se genera**, programa la producción **verificando la capacidad** de pistas y máquinas, **propone combinaciones de corte** que reducen el remanente, lleva los **saldos con lote y punto de reorden**, **sigue cada pedido** desde su confirmación en Odoo (código SO) hasta el despacho y muestra los **indicadores** de gestión.

> No reemplaza a Odoo 9.0: la cotización, la venta y la facturación siguen allí. El mantenimiento y la línea de EPS quedan fuera del alcance.

---

## 1. Requisitos

- **Python 3.11 o superior** (probado con 3.13) — <https://www.python.org/downloads/> (en Windows marque *Add python.exe to PATH*).
- Nada más: la base de datos por defecto es **SQLite** y el solver de optimización (CBC) viene dentro de PuLP.
- Opcional: PostgreSQL 14+ para producción.

## 2. Arranque rápido (paquete .zip)

El .zip trae la base `db.sqlite3` ya migrada y con datos.

| Sistema | Qué hacer |
|---|---|
| **Windows** | Doble clic en `iniciar.bat` |
| **Linux / macOS** | `chmod +x iniciar.sh && ./iniciar.sh` |

El script crea el entorno virtual, instala las dependencias, aplica las migraciones y abre <http://127.0.0.1:8000>.

## 3. Instalación manual

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py sembrar --demo        # catálogo real, roles, usuarios y datos de demostración
python manage.py runserver
```

Alternativa con *fixtures* (solo catálogo y usuarios, sin demostración):

```bash
python manage.py migrate
python manage.py loaddata fixtures/01_catalogo.json fixtures/02_usuarios.json
```

### Comandos propios

| Comando | Qué hace |
|---|---|
| `python manage.py sembrar` | Carga el catálogo real (pistas, máquinas, moldes, productos, insumos, dosificaciones, proveedores, parámetros), los 8 roles y los usuarios de prueba. Es idempotente. |
| `python manage.py sembrar --demo` | Además importa el registro 2025 (si está `datos/2025_Produccion.xlsm`) y genera un mes de operación de demostración con pedidos SO ficticios. |
| `python manage.py importar_produccion_2025 [ruta.xlsm]` | Importa la hoja `PRODUCCIÓN` (desde la fila 11) y `Resistencias`. Es la **prueba de aceptación**: reproduce 468 registros (455 corridas), 834.887,7 ml, 11.300,9 m de remanente (1,34 %), 83 cambios de máquina (mínimo 33) y 76 de molde (mínimo 32). |

Para regenerar la demostración con las fechas de hoy: borre `db.sqlite3` y `db.sqlite3.listo` y vuelva a ejecutar `iniciar` (o `migrate` + `sembrar --demo`).

## 4. Usuarios de prueba

Contraseña de todos: **`pretensa2026`**

| Usuario | Rol | Qué puede hacer |
|---|---|---|
| `admin` | Administrador | Todo; usuarios, roles y catálogos en `/admin/`; auditoría |
| `gerencia` | Gerencia de Producción y Logística | Programar y aprobar la producción, órdenes de compra, ver todo, tablero |
| `comercial` | Área comercial | Registrar pedidos confirmados (SO), consultar capacidad y stock, estado de pedidos |
| `laboratorio` | Laboratorio | Registrar el corte y cerrar corridas, registrar ensayos |
| `almacen` | Almacén y recepción | Ingresos de materia prima con lote, conteos y ajustes |
| `pista` | Encargado de pista | Programa del día y patrón de corte, inicio y fin del vaciado, cronometrar cambios |
| `despacho` | Despacho | Registrar despachos (fecha real y cantidades) |
| `consulta` | Consulta (Gerencia General) | Solo lectura del tablero y los reportes |

Cada rol ve únicamente sus opciones de menú; una URL ajena devuelve **403**.

## 5. Módulos

| Módulo | Funciones principales |
|---|---|
| **Seguimiento de pedidos** | Registro del pedido confirmado (código SO); **fecha comprometida** con la regla del Capítulo V en días hábiles (vigueta con existencia, vigueta sin existencia, premoldeado con pista, extrusora y materia prima, aviso si supera la solicitada); estados **Confirmado → Programado → En producción → En patio → Reservado → Despachado** con historial; **alertas de riesgo** diarias; **cambios de fecha con motivo**; despacho solo de pedidos reservados |
| **Producción** | **Plan maestro** (pronóstico por descomposición con señal de rastreo, programa maestro con **capacidad parametrizada** y requerimiento de materiales); **programa quincenal** (agrupa por máquina y molde, excepciones con motivo, aprobación con un día de anticipación) completado con la **regla de combinación de longitudes**; programa del día con el **aviso del cambio**; cierre con **ensayo de transferencia**; cambio estandarizado con **lista de verificación**; ensayos |
| **Inventario** | Lotes y movimientos (FIFO), consumo automático al cerrar cada corrida, órdenes de compra con entrega esperada y plazo real, **política por clase ABC** (Cuadro 5.2): cemento y acero con **plazo por tres puntos**, SS = 1,65·d·σL, punto de reorden con el consumo programado y **lote** limitado por el almacén; **punto de reorden de la vigueta por longitud**; esquema del patio F1–F6 |
| **Tablero y reportes** | **Tablero de 13 indicadores** (Tabla 5.14) con semáforo, evolución de 12 meses, reporte mensual y vista por área; pestaña **Línea base 2025**; PDF del programa, parte diario, kárdex, estado de pedidos, **trazabilidad pedido → corrida → lote → ensayo** |

## 6. Algoritmos de cálculo industrial

Explicados con fórmulas y ejemplos resueltos en [`docs/algoritmos/`](docs/algoritmos/):

1. [Combinación de longitudes (corte unidimensional, Gilmore–Gomory + FFD/BFD)](docs/algoritmos/01_corte_unidimensional.md) — `apps/optimizacion/corte.py`
2. [Programación, secuenciación y promesa de entrega](docs/algoritmos/02_secuenciacion_y_capacidad.md) — `apps/optimizacion/secuenciacion.py`, `apps/pedidos/servicios.py`
3. [Cambios de máquina y de molde reales y mínimos](docs/algoritmos/03_cambios_maquina_molde.md) — `apps/optimizacion/cambios.py`
4. [Inventarios: consumo, ABC, punto de reorden y stock de emergencia](docs/algoritmos/04_inventarios.md) — `apps/optimizacion/inventarios.py`, `apps/inventario/servicios.py`
5. [Procedimientos del Capítulo V (versión 52)](docs/algoritmos/05_capitulo_V.md): pronóstico y programa maestro, regla quincenal, regla de combinación, inventario por tres puntos, fecha comprometida y tablero — `apps/optimizacion/pronostico.py`, `maestro.py`, `regla_corte.py`, `apps/produccion/planificacion.py`, `apps/reportes/tablero.py`

## 7. Cambiar a PostgreSQL

```bash
pip install "psycopg[binary]"
createdb pretensa
# en el archivo .env (copie .env.example):
DATABASE_URL=postgres://usuario:clave@localhost:5432/pretensa
python manage.py migrate
python manage.py sembrar --demo
```

## 8. Pruebas

```bash
python manage.py test tests
```

162 pruebas automáticas organizadas por historia de usuario: validación de entrada (rangos y tipos), precisión de los algoritmos (contra soluciones exactas por fuerza bruta y 1.450 instancias aleatorias), comportamiento de la interfaz, integridad de datos y los datos reales de 2025 (83/33 y 76/32). El **Informe del Plan y Matriz de Ejecución de Pruebas** está en [`docs/pruebas/Informe_Plan_y_Matriz_de_Pruebas_PRETENSA.pdf`](docs/pruebas/), con los resultados de ambos ciclos, la cobertura (94 %) y las capturas antes y después de corregir los 15 defectos encontrados.

## 9. Estructura

```
pretensa-sistema/
├── manage.py · requirements.txt · .env.example · iniciar.bat · iniciar.sh
├── pretensa/            configuración (settings, urls)
├── apps/
│   ├── cuentas/         roles, control de acceso, auditoría
│   ├── catalogo/        pistas, máquinas, moldes, productos, insumos, proveedores, dosificaciones, parámetros
│   ├── pedidos/         pedidos, líneas, despacho, promesa de entrega
│   ├── produccion/      programas, corridas, patrones de corte, cambios, ensayos, importación 2025
│   ├── inventario/      lotes, movimientos, órdenes de compra, producto terminado
│   ├── optimizacion/    algoritmos puros: corte 1D, secuenciación, cambios, ABC y ROP
│   └── reportes/        tablero, PDF y Excel, trazabilidad
├── templates/ · static/  interfaz (Bootstrap 5 y Chart.js incluidos, funciona sin internet)
├── fixtures/            catálogo y usuarios
├── datos/               2025_Produccion.xlsm (confidencial: no se sube al repositorio)
├── tests/               pruebas automáticas
└── docs/                historias de usuario, casos de uso, ER, arquitectura, plan de pruebas, algoritmos, sprints
```

## 10. Datos y supuestos

- Los datos del catálogo son los del brief (sección 8) y del documento del proyecto. Lo que la empresa aún no ha medido queda como **parámetro editable** en *Parámetros*: ancho de corte y muestra de laboratorio (hoy incluidos en el mínimo técnico), nivel de servicio, plazos de reposición supuestos, precio del aditivo, acero de los premoldeados, objetivo de reposición y ocupación mínima.
- Los pedidos, clientes y la operación de octubre de 2026 de la demostración son **ficticios**. No se usan nombres reales de personas: clientes por código y proveedores personas naturales por código (AGR-01, ACE-02…).
- `datos/2025_Produccion.xlsm` es información interna de Pretensa: está en el `.gitignore` para no publicarla en un repositorio público.
