"""Menú lateral filtrado por rol: cada usuario ve solo las opciones de su rol."""
from django.urls import reverse

from . import roles as R

MENU = [
    ("General", [
        ("Inicio", "inicio", "house", R.TODOS),
        ("Tablero de indicadores", "reportes:tablero", "speedometer2", R.VER_TABLERO_GESTION),
        ("Línea base 2025", "reportes:linea_base", "clipboard-data", R.VER_TABLERO),
    ]),
    ("Seguimiento de pedidos", [
        ("Pedidos", "pedidos:lista", "receipt", R.VER_PEDIDOS),
        ("Nuevo pedido confirmado", "pedidos:crear", "plus-circle", R.EDITAR_PEDIDOS),
        ("Consultar capacidad y stock", "pedidos:capacidad", "calendar-check", R.EDITAR_PEDIDOS),
        ("Alertas de riesgo", "pedidos:alertas", "exclamation-triangle", R.EDITAR_PEDIDOS + [R.CONSULTA]),
        ("Despachos pendientes", "pedidos:despachos", "truck", R.REGISTRAR_DESPACHO + [R.GERENCIA]),
    ]),
    ("Producción", [
        ("Plan maestro y pronóstico", "produccion:maestro", "graph-up-arrow", R.VER_PLAN_MAESTRO),
        ("Programas de producción", "produccion:programas", "calendar3", R.VER_PROGRAMA),
        ("Programa del día", "produccion:programa_dia", "list-check", R.VER_PROGRAMA),
        ("Corridas", "produccion:corridas", "bar-chart-steps", R.VER_CORRIDAS),
        ("Regla de combinación", "produccion:regla", "rulers", R.USAR_CORTE),
        ("Optimizador de corte (comparación)", "produccion:corte", "scissors", R.USAR_CORTE),
        ("Cambios de máquina y molde", "produccion:cambios", "arrow-left-right", R.VER_CORRIDAS),
        ("Ensayos de resistencia", "produccion:ensayos", "clipboard-data", R.VER_CORRIDAS),
    ]),
    ("Inventario", [
        ("Materia prima", "inventario:insumos", "box-seam", R.VER_INVENTARIO),
        ("Ingreso de materia prima", "inventario:ingreso", "box-arrow-in-down", R.EDITAR_INVENTARIO),
        ("Conteo y ajuste", "inventario:ajuste", "sliders", R.EDITAR_INVENTARIO),
        ("Órdenes de compra", "inventario:ordenes", "cart", R.ORDENES_COMPRA),
        ("Clasificación ABC y reorden", "inventario:abc", "sort-down", R.VER_INVENTARIO),
        ("Producto terminado", "inventario:pt", "grid-3x3", R.VER_PT),
        ("Esquema del patio", "inventario:patio", "map", R.VER_PT),
    ]),
    ("Reportes y control", [
        ("Reportes", "reportes:indice", "file-earmark-pdf", R.VER_REPORTES),
        ("Trazabilidad", "reportes:trazabilidad", "diagram-3", R.VER_TRAZABILIDAD),
        ("Parámetros", "catalogo:parametros", "gear", R.VER_PARAMETROS),
        ("Auditoría", "cuentas:auditoria", "shield-check", [R.ADMIN]),
    ]),
]


def menu(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    secciones = []
    for titulo, items in MENU:
        visibles = [
            {"etiqueta": e, "url": reverse(n), "icono": i, "activo": request.path == reverse(n)}
            for e, n, i, roles in items
            if R.tiene_rol(user, roles)
        ]
        if visibles:
            secciones.append({"titulo": titulo, "items": visibles})
    es_admin = R.tiene_rol(user, [R.ADMIN])
    nombres = sorted(R.roles_de(user)) or (["Administrador"] if user.is_superuser else [])
    return {"menu_secciones": secciones, "es_admin": es_admin, "roles_usuario": ", ".join(nombres)}
