# Plan de pruebas con criterios de la ISO/IEC 25010

## 1. Alcance y enfoque
Se evalúan las cuatro características de calidad del producto que fija el proyecto: **adecuación funcional, usabilidad, seguridad y mantenibilidad** (ISO/IEC 25010, 2011). Las pruebas funcionales son de **caja negra** (entradas y salidas esperadas) y están automatizadas en `tests/`. La usabilidad se valida con los usuarios en una sesión guiada.

```bash
python manage.py test tests          # 34 pruebas automáticas
```

## 2. Adecuación funcional (completitud, corrección, pertinencia)

| ID | Caso de prueba | Entrada | Resultado esperado | Prueba automática | Estado |
|---|---|---|---|---|---|
| PF-01 | Corte del pedido P96 | LH 16/60, 63 piezas en 7 longitudes, pista 165 m | 1 corrida; remanente por hilera ≤ FFD y ≥ mínimo técnico; demanda cubierta | `test_corte.test_p96_no_peor_que_ffd_y_nunca_negativo` | Aprobada |
| PF-02 | Relleno con stock | P96 + 2,50/3,00/3,50/4,00 | remanente evitable < 0,5 m | `test_corte.test_relleno_reduce_el_remanente` | Aprobada |
| PF-03 | Óptimo frente a FFD | 2×4 y 4×3 en barra 10 | FFD 3 corridas; óptimo 2 | `test_corte.test_caso_donde_gilmore_gomory_gana` | Aprobada |
| PF-04 | Consumo por dosificación | Cierre de VP 2, 14 × 165 m | cemento 5.772,69 kg; arena 14,07 m³; grava 8,89 m³; acero 1.335,18 kg | `test_inventario.test_cerrar_corrida_descuenta_segun_dosificacion` | Aprobada |
| PF-05 | Saldo nunca negativo | Cierre con cemento insuficiente | se rechaza y no se guarda nada | `test_inventario.test_sin_saldo_no_se_cierra_ni_queda_negativo` | Aprobada |
| PF-06 | Despacho descuenta el patio | 150 de 200 piezas | saldo 50; pedido «Despachado»; no se despacha lo que no hay | `test_inventario.test_despacho_descuenta_producto_terminado` | Aprobada |
| PF-07 | FIFO por lote | 2 lotes de 1.000, consumo 1.500 | lote 1 = 0; lote 2 = 500 | `test_inventario.test_consumo_fifo_por_lote` | Aprobada |
| PF-08 | ROP con plazo constante | d = 9.000/13.000…, L = 4, 95 % | SS = 6.579,4; ROP = 50.579,4 | `test_reorden.test_plazo_constante` | Aprobada |
| PF-09 | ROP con plazo variable | plazos 2, 4, 6; 90 % | SS = z·√(L·σd² + d̄²·σL²) | `test_reorden.test_plazo_variable` | Aprobada |
| PF-10 | Plazo desde órdenes de compra | 2 órdenes de 2 y 4 días | L = 3 días | `test_reorden.test_plazo_sale_de_las_ordenes_de_compra` | Aprobada |
| PF-11 | Promesa con pistas ocupadas | pistas 1–3 ocupadas 3 días | fecha = día 5 | `test_pedidos.test_promesa_respeta_capacidad_de_pistas` | Aprobada |
| PF-12 | Promesa con máquina saturada | 3 corridas, extrusora 2/día | fecha = día 3 | `test_pedidos.test_promesa_respeta_capacidad_de_la_maquina` | Aprobada |
| PF-13 | Reserva de capacidad | 3 pedidos sucesivos | días 2, 2 y 3 | `test_pedidos.test_pedidos_comprometidos_reservan_capacidad` | Aprobada |
| PF-14 | Marca de atraso | despacho 2 días después de lo comprometido | «Atrasado», 2 días | `test_pedidos.test_atrasado_si_se_despacha_despues_de_lo_comprometido` | Aprobada |
| PF-15 | Ciclo de estados | programar → iniciar → cerrar → despachar | Confirmado → … → Despachado | `test_pedidos.test_estados_del_pedido` | Aprobada |
| PF-16 | Cambios reales y mínimos | secuencia de ejemplo | 4 reales / 2 mínimos en pista 1 | `test_cambios.test_secuencia_de_ejemplo` | Aprobada |
| PF-17 | Agrupamiento sin atraso | A B A B con holgura | EDD 3 cambios; agrupado 1; 0 atrasadas | `test_cambios.test_secuenciacion_agrupa_sin_atrasar` | Aprobada |
| PF-18 | **Aceptación con el Excel 2025** | `2025_Produccion.xlsm` | 468 registros / 455 corridas; 834.887,7 ml; 11.300,9 m (1,34 %); 83/33 y 76/32; 97 h; 2.548,5 m evitables | `test_cambios.AceptacionExcel2025Test` | Aprobada |
| PF-19 | ABC | consumos de la Tabla 4.5 | CEM A, ACE A (84,5 %), ARE B, GRA C, ADI C | `test_inventario.test_abc_reproduce_tabla_4_5` | Aprobada |
| PF-20 | Flujo completo por la interfaz | pedido SO131841 (P96) | programa → cierre → despacho → trazabilidad PDF | `test_flujo.test_de_la_confirmacion_al_despacho` | Aprobada |

## 3. Seguridad (confidencialidad, integridad, responsabilidad, autenticidad)

| ID | Caso | Resultado esperado | Prueba | Estado |
|---|---|---|---|---|
| PS-01 | Acceso sin sesión | redirige al ingreso | `test_roles.test_anonimo_va_al_login` | Aprobada |
| PS-02 | URL de otro rol | 403 para los 7 roles operativos | `test_roles.test_permitido_y_prohibido_por_rol` | Aprobada |
| PS-03 | Menú por rol | cada rol ve solo sus opciones | `test_roles.test_menu_filtrado` | Aprobada |
| PS-04 | Responsabilidad | la auditoría registra usuario, acción y registro | `test_roles.test_auditoria_registra_usuario` | Aprobada |
| PS-05 | Integridad | operaciones atómicas; saldos solo cambian por movimientos | PF-05, PF-07 | Aprobada |
| PS-06 | Contraseñas | almacenadas con hash PBKDF2 (Django); formularios con token CSRF | Revisión | Aprobada |
| PS-07 | Datos personales | clientes y proveedores personas naturales solo por código | Revisión de datos semilla | Aprobada |

## 4. Usabilidad (reconocibilidad, aprendizaje, operabilidad, protección contra errores)
Sesión guiada con un usuario por rol (11 informantes del proyecto), con tareas cronometradas y el cuestionario SUS:

| Tarea | Rol | Criterio |
|---|---|---|
| Registrar un pedido de 3 líneas y comprometer fecha | Comercial | < 3 min, sin ayuda |
| Generar, comparar y aprobar el programa de la semana | Gerencia | < 5 min |
| Cerrar una corrida con su remanente | Laboratorio | < 2 min (frente a cuaderno + transcripción) |
| Registrar un ingreso con guía y orden de compra | Almacén | < 2 min |
| Despachar un pedido | Despacho | < 1 min |
| Encontrar los lotes de cemento de un pedido | Gerencia | < 1 min |

Protección contra errores ya implementada: validación de rango de longitudes por producto, formato SO, fechas imposibles, cantidades negativas, despacho mayor que lo pendiente o que el patio, fecha comprometida anterior a la factible. Interfaz íntegramente en español, adaptable a celular (Bootstrap).

## 5. Mantenibilidad (modularidad, reusabilidad, analizabilidad, modificabilidad, capacidad de prueba)
- **Modularidad:** 7 apps con responsabilidades separadas; los algoritmos no dependen de Django.
- **Modificabilidad:** tiempos, normas, stock de emergencia, nivel de servicio y costos son parámetros editables; catálogos en `/admin/`.
- **Analizabilidad:** código comentado en español, una página por algoritmo en `docs/algoritmos/`.
- **Capacidad de prueba:** 34 pruebas automáticas, incluida la aceptación con los datos reales de 2025.
