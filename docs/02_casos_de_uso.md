# Casos de uso

## Diagrama general

```mermaid
flowchart LR
    COM([Área comercial])
    GER([Gerencia de Producción])
    LAB([Laboratorio])
    ALM([Almacén])
    PIS([Encargado de pista])
    DES([Despacho])
    CON([Gerencia General])
    ADM([Administrador])
    ODOO[[Odoo 9.0<br/>venta y facturación]]

    subgraph Sistema web PRETENSA
      CU01((CU-01 Registrar pedido confirmado))
      CU02((CU-02 Calcular promesa de entrega))
      CU03((CU-03 Generar y aprobar programa))
      CU04((CU-04 Optimizar corte))
      CU05((CU-05 Ejecutar corrida))
      CU06((CU-06 Cerrar corrida))
      CU07((CU-07 Registrar ensayo))
      CU08((CU-08 Registrar ingreso de MP))
      CU09((CU-09 Ajustar por conteo))
      CU10((CU-10 Gestionar órdenes de compra))
      CU11((CU-11 Registrar despacho))
      CU12((CU-12 Consultar tablero y reportes))
      CU13((CU-13 Consultar trazabilidad))
      CU14((CU-14 Administrar usuarios y catálogos))
      CU15((CU-15 Registrar cambio de máquina o molde))
    end

    ODOO -. código SO .-> COM
    COM --> CU01 --> CU02
    GER --> CU03 --> CU04
    PIS --> CU05
    PIS --> CU15
    LAB --> CU06
    LAB --> CU07
    ALM --> CU08
    ALM --> CU09
    GER --> CU10
    DES --> CU11
    GER --> CU12
    CON --> CU12
    GER --> CU13
    ADM --> CU14
    CU06 -. include .-> CU16((Descontar MP por dosificación))
    CU06 -. include .-> CU17((Ingresar PT al patio))
    CU11 -. include .-> CU18((Descontar PT))
```

## Especificación de los casos principales

### CU-01 / CU-02 Registrar pedido confirmado y comprometer fecha
- **Actor:** Área comercial. **Precondición:** el pedido está confirmado en Odoo (código SO).
- **Flujo:** 1) ingresa SO, código de cliente, fechas y líneas; 2) pulsa *Verificar capacidad*; 3) el sistema calcula la fecha factible (stock o primeras ventanas de pista + máquina, reservando lo ya comprometido); 4) el usuario acepta o elige una fecha posterior; 5) el sistema guarda y deja el pedido «Confirmado».
- **Excepciones:** longitud fuera del rango del producto; código SO con formato inválido o repetido; fecha anterior a la factible (se corrige a la factible).

### CU-03 Generar y aprobar programa
- **Actor:** Gerencia. **Flujo:** 1) elige la fecha de inicio y si incluye reposición de stock y relleno; 2) el sistema corta la demanda por producto, asigna piezas a pedidos y simula EDD y EDD con agrupamiento; 3) muestra el balance; 4) gerencia guarda con una regla (borrador); 5) aprueba. **Postcondición:** corridas programadas; pedidos «Programado».

### CU-05 / CU-06 Ejecutar y cerrar corrida
- **Actores:** Encargado de pista (inicio y fin del vaciado), Laboratorio (cierre). **Flujo del cierre:** 1) registra piezas cortadas por longitud, remanente por hilera, metros observados y ubicación; 2) el sistema calcula ml efectivos y remanente evitable, descuenta la materia prima por lote (FIFO), ingresa el producto al patio y actualiza los pedidos. **Excepción:** saldo insuficiente → no se guarda nada y se informa qué insumo falta.

### CU-11 Registrar despacho
- **Actor:** Despacho. **Flujo:** 1) elige el pedido; 2) indica fecha real y piezas por línea; 3) el sistema valida pendiente y saldo del patio, descuenta el producto terminado y recalcula el estado. **Postcondición:** si la fecha real supera la comprometida, el pedido queda «Atrasado».

### CU-13 Consultar trazabilidad
- **Actores:** Gerencia, Laboratorio, Comercial, Consulta. **Flujo:** ingresa un SO o un código de corrida; el sistema muestra las corridas, los lotes consumidos con su proveedor y los ensayos; puede exportar a PDF.
