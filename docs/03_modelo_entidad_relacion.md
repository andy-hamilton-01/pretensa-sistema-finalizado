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

    PRODUCTO ||--o{ EXISTENCIA_PT : "producto x longitud x ubicación"
    PRODUCTO ||--o{ MOVIMIENTO_PT : ""
    CORRIDA |o--o{ MOVIMIENTO_PT : "entrada"
    DESPACHO |o--o{ MOVIMIENTO_PT : "salida"

    PEDIDO {
        string codigo_SO UK
        date fecha_confirmacion
        date fecha_solicitada
        date fecha_comprometida
        string estado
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

## Otras tablas
- `Parametro`: valores editables (tiempos de cambio, nivel de servicio, stock de emergencia, normas, costos).
- `Auditoria`: usuario, acción, registro y fecha de cada creación, modificación o eliminación de los registros principales.
- Usuarios y roles: tablas `auth_user` y `auth_group` de Django.
