# Modelo entidad-relación

Base de datos relacional normalizada (3FN). Las tablas se crean con las migraciones de Django; la misma estructura funciona en SQLite y en PostgreSQL.

```mermaid
erDiagram
    MAQUINA ||--o{ FAMILIA : "moldea"
    MAQUINA ||--o{ MOLDE : "usa"
    FAMILIA ||--o{ PRODUCTO : "agrupa"
    FAMILIA ||--o{ DOSIFICACION : "lista de materiales"
    INSUMO ||--o{ DOSIFICACION : ""
    FAMILIA }o--o{ PISTA : "permitida en"
    MOLDE |o--o{ PRODUCTO : ""
    PROVEEDOR }o--o{ INSUMO : "abastece"

    CLIENTE ||--o{ PEDIDO : "realiza"
    PEDIDO ||--|{ LINEA_PEDIDO : "contiene"
    PRODUCTO ||--o{ LINEA_PEDIDO : ""
    PEDIDO ||--o{ DESPACHO : "se entrega en"
    DESPACHO ||--|{ DESPACHO_LINEA : ""
    LINEA_PEDIDO ||--o{ DESPACHO_LINEA : ""

    PROGRAMA_PRODUCCION |o--o{ CORRIDA : "programa"
    PISTA ||--o{ CORRIDA : "ocupa"
    PRODUCTO ||--o{ CORRIDA : ""
    MAQUINA ||--o{ CORRIDA : ""
    CORRIDA ||--o{ PIEZA_CORRIDA : "patrón de corte"
    LINEA_PEDIDO |o--o{ PIEZA_CORRIDA : "asignada a"
    CORRIDA ||--o{ ENSAYO : "se ensaya"
    CORRIDA |o--o{ EVENTO_CAMBIO : ""
    PISTA ||--o{ EVENTO_CAMBIO : ""

    INSUMO ||--o{ ORDEN_COMPRA : ""
    PROVEEDOR ||--o{ ORDEN_COMPRA : ""
    ORDEN_COMPRA |o--o{ LOTE_MATERIA_PRIMA : "se recibe como"
    INSUMO ||--o{ LOTE_MATERIA_PRIMA : ""
    LOTE_MATERIA_PRIMA ||--o{ MOVIMIENTO_INVENTARIO : ""
    CORRIDA |o--o{ MOVIMIENTO_INVENTARIO : "consume"

    PEDIDO ||--o{ HISTORIAL_ESTADO : "ciclo de estados"
    PEDIDO ||--o{ CAMBIO_FECHA : "cambios de fecha con motivo"
    PROGRAMA_PRODUCCION ||--o{ EXCEPCION_SECUENCIA : "paso 5 de la regla"
    CORRIDA |o--o{ EXCEPCION_SECUENCIA : ""

    PRODUCTO ||--o{ EXISTENCIA_PT : "producto x longitud x ubicación"
    PRODUCTO ||--o{ MOVIMIENTO_PT : ""
    CORRIDA |o--o{ MOVIMIENTO_PT : "entrada"
    DESPACHO |o--o{ MOVIMIENTO_PT : "salida"

    PEDIDO {
        string codigo_SO UK
        date fecha_confirmacion
        date fecha_solicitada
        date fecha_comprometida
        string estado "confirmado, programado, en_produccion, en_patio, reservado, despachado"
        datetime reservado_en
        string ubicacion_reserva
    }
    HISTORIAL_ESTADO {
        string estado
        datetime fecha
        int usuario_id
    }
    CAMBIO_FECHA {
        date fecha_anterior
        date fecha_nueva
        string motivo "lista cerrada"
        string detalle
        int usuario_id
        datetime registrado_en
    }
    EXCEPCION_SECUENCIA {
        string pedidos
        string motivo
        datetime registrado_en
    }
    VENTA_MENSUAL {
        int anio
        int mes
        decimal ml
        string origen
    }
    CAPACIDAD_PLANTA {
        int corridas_dia_planta "vacío = sin límite"
        int corridas_dia_viguetera
        int corridas_dia_extrusora
        date vigente_desde
        date vigente_hasta
    }
    INSUMO {
        string codigo UK
        decimal precio_unitario
        decimal consumo_anual_estimado
        string clase_abc
        decimal plazo_min_d
        decimal plazo_probable_d
        decimal plazo_max_d
        decimal lote_adoptado
        decimal capacidad_almacen
        decimal umbral_gerencia
    }
    EVENTO_CAMBIO {
        string tipo_cambio "e_v, v_e, molde"
        datetime inicio
        datetime fin
        bool pista_limpia
        bool molde_correcto
        bool ganchos_colocados
        bool cargador_reservado
    }
    MUESTREO_CUADRILLA {
        date fecha
        decimal minutos_operacion
        decimal minutos_totales
    }
    LINEA_PEDIDO {
        decimal longitud_m
        int cantidad
        bool atender_de_stock
    }
    CORRIDA {
        string codigo
        date fecha
        int hileras
        decimal longitud_pista_m
        string grupo_combinado
        string estado
        decimal remanente_por_hilera_m
        decimal remanente_total_m
        decimal ml_efectivos
        decimal remanente_esperado_m
    }
    PIEZA_CORRIDA {
        decimal longitud_m
        int piezas_por_hilera
        int cantidad_plan
        int cantidad_real
        bool es_relleno
        int ajuste_regla "piezas que sumó o restó la regla (tope 5 %)"
        string ubicacion
    }
    LOTE_MATERIA_PRIMA {
        string codigo UK
        string guia
        date fecha_ingreso
        decimal cantidad
        decimal saldo
    }
    MOVIMIENTO_INVENTARIO {
        datetime fecha
        string tipo
        decimal cantidad
        decimal saldo_resultante
    }
    ORDEN_COMPRA {
        string codigo UK
        date fecha_pedido
        date fecha_esperada
        date fecha_recepcion
        decimal cantidad
    }
    ENSAYO {
        string edad
        date fecha
        decimal resistencia_mpa
    }
    EXISTENCIA_PT {
        decimal longitud_m
        string ubicacion
        int cantidad
    }
```

## Cadena de trazabilidad

`PEDIDO → LINEA_PEDIDO → PIEZA_CORRIDA → CORRIDA → MOVIMIENTO_INVENTARIO → LOTE_MATERIA_PRIMA → PROVEEDOR` y `CORRIDA → ENSAYO`.
Desde un pedido se llega a las corridas que lo produjeron, a los lotes de cemento, acero y agregados que consumieron y a sus ensayos de resistencia: el vínculo que hoy falta (Capítulo IV).

## Entidades agregadas por el Capítulo V (versión 52)
- `VentaMensual` (año, mes, ml, origen): las doce ventas de 2025 (Tabla 3.9) y las que se registren después; base del pronóstico y de la señal de rastreo.
- `CapacidadPlanta` (corridas por día de la planta —opcional—, de la viguetera y de la extrusora, con vigencia): la capacidad es un parámetro; la empresa declara una corrida por día y falta confirmar si es de la planta o de cada máquina.
- `CambioFecha` (pedido, fecha anterior, nueva, motivo de lista cerrada + detalle, usuario, fecha-hora) y `HistorialEstado` (pedido, estado, fecha-hora, usuario).
- `ExcepcionSecuencia` (programa, corrida, pedidos, motivo): paso 5 de la regla quincenal.
- `MuestreoCuadrilla`: ocupación de la cuadrilla por muestreo trimestral (indicador 5).
- Parámetros del plazo por tres puntos en `Insumo` (mínimo, más probable, máximo), lote adoptado, capacidad del almacén y umbral de la gerencia; `fecha_esperada` en `OrdenCompra`; `ajuste_regla` en `PiezaCorrida`; lista de verificación y tipo de cambio en `EventoCambio`.

## Otras tablas
- `Parametro`: valores editables (tiempos de cambio, nivel de servicio, normas, costos, curado y margen de la fecha comprometida, ventana de secuenciación, tope de la regla, stock de seguridad de la vigueta, ml y m³ por corrida, costo de pedir, tasa de mantener, N órdenes para el plazo real…).
- `Auditoria`: usuario, acción, registro y fecha de cada creación, modificación o eliminación de los registros principales.
- Usuarios y roles: tablas `auth_user` y `auth_group` de Django.
