# Arquitectura

## Tres capas sobre el patrón MVT de Django

```mermaid
flowchart TB
    subgraph P[Capa de presentación]
      NAV[Navegador<br/>Bootstrap 5 · Chart.js]
      TPL[Plantillas Django<br/>templates/]
    end
    subgraph N[Capa de negocio]
      V[Vistas<br/>apps/*/views.py<br/>control de acceso por rol]
      S[Servicios<br/>apps/*/servicios.py<br/>reglas y transacciones]
      A[Algoritmos puros<br/>apps/optimizacion/<br/>corte · regla de combinación · secuenciación quincenal<br/>cambios · pronóstico · programa maestro · ABC/ROP/EOQ]
      R[Reportes<br/>ReportLab · openpyxl]
    end
    subgraph D[Capa de datos]
      M[Modelos ORM<br/>apps/*/models.py]
      DB[(SQLite / PostgreSQL)]
    end
    NAV <--> TPL
    TPL <--> V
    V --> S
    S --> A
    V --> R
    S --> M
    R --> M
    M <--> DB
```

| Capa | Componentes | Responsabilidad |
|---|---|---|
| Presentación | Plantillas (T de MVT), CSS y JS locales | Formularios y vistas en español, menú filtrado por rol, gráficos |
| Negocio | Vistas (V de MVT), servicios, algoritmos, reportes | Validación, reglas (consumo FIFO, fecha comprometida en días hábiles, ciclo de estados, alertas), cálculo industrial, tablero de 13 indicadores, PDF/Excel |
| Datos | Modelos (M de MVT), migraciones | Persistencia normalizada, integridad referencial, transacciones atómicas |

## Decisiones de diseño
- **Algoritmos sin dependencia de Django** (`apps/optimizacion/`): se prueban de forma aislada y se pueden explicar con lápiz y papel.
- **Servicios transaccionales** (`@transaction.atomic`): el cierre de una corrida, un despacho o un ajuste se guardan completos o no se guardan.
- **Control de acceso** (`apps/cuentas/roles.py`): un solo decorador `@rol_requerido` y una sola definición de qué rol accede a qué; el mismo mapa construye el menú.
- **Auditoría** por señales `post_save`/`post_delete` con el usuario de la petición.
- **Sin dependencias de internet en ejecución**: Bootstrap, iconos y Chart.js están en `static/vendor/`; el solver CBC viene en PuLP.
- **Integración con Odoo** por el código SO (sin acoplamiento técnico): el sistema recibe el pedido confirmado y lo sigue hasta el despacho.

## Algoritmos del Capítulo V y dónde viven

| Apartado | Algoritmo | Módulo puro | Servicio y pantalla |
|---|---|---|---|
| 5.2.1.1 a | Pronóstico por descomposición, señal de rastreo, SS de la vigueta | `optimizacion/pronostico.py` | `produccion/planificacion.py` · Plan maestro |
| 5.2.1.1 b–c | Programa maestro con capacidad por recurso y explosión de materiales | `optimizacion/maestro.py` | `produccion/planificacion.py` · Plan maestro |
| 5.2.1.2 | Regla quincenal (pasos 1, 3, 4, 5 y 6) y ventanas de agrupamiento | `optimizacion/secuenciacion.py`, `optimizacion/cambios.py` | Programas de producción · Cambios |
| 5.2.1.3 | Regla de combinación `ajuste_por_regla()` (por defecto en el programa) | `optimizacion/regla_corte.py` | Regla de combinación; Gilmore–Gomory queda en el Optimizador de corte como comparación |
| 5.2.1.4 | Tres puntos, SS = 1,65·d·σL, ROP, EOQ, política por clase y ROP por longitud | `optimizacion/inventarios.py` | `inventario/servicios.py` · Materia prima, Producto terminado |
| 5.2.1.5 | Regla de la fecha comprometida, estados, alertas | — | `pedidos/servicios.py` · Pedidos, Alertas de riesgo |
| 5.2.1.6 | 13 indicadores con semáforo | — | `reportes/tablero.py` · Tablero de indicadores |

Los días hábiles (lunes a sábado, 313 al año) se calculan en `catalogo/calendario.py`.

## Módulos (apps)

```mermaid
flowchart LR
    cuentas --> catalogo
    pedidos --> catalogo
    pedidos --> produccion
    produccion --> catalogo
    produccion --> inventario
    produccion --> optimizacion
    pedidos --> optimizacion
    inventario --> optimizacion
    reportes --> pedidos
    reportes --> produccion
    reportes --> inventario
```

## Despliegue
- **Prototipo / defensa:** `iniciar.bat` o `iniciar.sh` → servidor de desarrollo en `127.0.0.1:8000` con SQLite.
- **Alertas diarias:** `python manage.py alertas_diarias` (programable con el Programador de tareas de Windows o cron) lista las alertas de riesgo de los pedidos para el área comercial; la misma lista aparece en la pantalla «Alertas de riesgo».
- **Producción (recomendado):** PostgreSQL (`DATABASE_URL`), `DEBUG=False`, `SECRET_KEY` propia, `python manage.py collectstatic` y un servidor WSGI (gunicorn o waitress) detrás de Nginx/IIS en el alojamiento que la empresa ya paga.
