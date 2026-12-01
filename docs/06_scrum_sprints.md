# Planificación Scrum

**Roles:** Product Owner — Gerencia de Producción y Logística (pedido expreso de la gerencia). Scrum Master y equipo de desarrollo — el postulante. Interesados — áreas comercial, laboratorio, almacén, pista, despacho y sistemas.
**Duración del sprint:** 1 semana. **Definición de terminado:** historia implementada, con pruebas automáticas que pasan, en español y revisada con el usuario del rol.

| Sprint | Objetivo | Historias | Entregable |
|---|---|---|---|
| 1 | Base del sistema y seguridad | HU-20, HU-21 | Proyecto Django, 8 roles, control de acceso con 403, auditoría, catálogo real (pistas, máquinas, moldes, productos, insumos, dosificaciones, proveedores, parámetros) |
| 2 | Registro en el punto de origen | HU-01, HU-04, HU-08, HU-10, HU-11, HU-13, HU-14, HU-18 | Pedidos con SO y fechas; corridas con piezas y remanente; ingresos con lote; consumo automático FIFO; despacho; ajustes |
| 3 | Algoritmos de cálculo industrial | HU-02, HU-03, HU-05, HU-06, HU-07, HU-15, HU-16, HU-17 | Corte 1D (Gilmore–Gomory + FFD/BFD), secuenciación EDD/agrupada con capacidad, promesa de entrega, ROP y ABC, cambios reales y mínimos, programa del día |
| 4 | Control, reportes y validación | HU-09, HU-12, HU-19, HU-22, HU-23 | Tablero, PDF y Excel, trazabilidad, importación del Excel 2025 como prueba de aceptación, plan de pruebas ISO/IEC 25010, documentación |
| 5 | Alineación con el Capítulo V (versión 52) | HU-02, HU-04, HU-18, HU-24 a HU-31 | Estados En patio y Reservado, fecha comprometida en días hábiles, alertas y cambios de fecha; plan maestro con pronóstico y capacidad parametrizada; regla quincenal y cambio estandarizado; regla de combinación; inventario por tres puntos y por longitud; tablero de 13 indicadores; pruebas oráculo de las Tablas 5.2 a 5.12 |

## Backlog pendiente (siguientes incrementos)
- Confirmar con la empresa si la «corrida por día» es de toda la planta o de cada máquina y registrarlo en Capacidad de la planta.
- Cargar la lista de las 211 corridas de la muestra del diagnóstico para reproducir la Tabla 5.9 con los criterios del sistema (diferencia menor a un punto, explicada en TD-06).
- Adelantar automáticamente una corrida de vigueta cuando la fecha lo exige (regla 2: hoy se informa la fecha y la gerencia decide).
- Programar **pistas combinadas** automáticamente cuando dos espesores de losa ocupan poco una corrida (hoy la propuesta solo lo advierte).
- Lectura del pedido desde Odoo por su API (XML-RPC) en lugar de registrarlo a mano.
- Registro simple de fallas de maquinaria (hallazgo fuera del alcance; solo sugerencia).
- Tiempo estándar del cambio a partir de los cronometrajes, cuando haya suficientes observaciones.
