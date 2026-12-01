"""
Roles del sistema y control de acceso.

Cada rol es un Grupo de Django. Una vista se protege con el decorador
``@rol_requerido(...)``: si el usuario no pertenece a ninguno de los roles
indicados recibe un error 403 (prohibido). El Administrador y el superusuario
tienen acceso a todo.
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

ADMIN = "Administrador"
GERENCIA = "Gerencia de Producción y Logística"
COMERCIAL = "Área comercial"
LABORATORIO = "Laboratorio"
ALMACEN = "Almacén y recepción"
PISTA = "Encargado de pista"
DESPACHO = "Despacho"
CONSULTA = "Consulta (Gerencia General)"

TODOS = [ADMIN, GERENCIA, COMERCIAL, LABORATORIO, ALMACEN, PISTA, DESPACHO, CONSULTA]

# Conjuntos de roles por funcionalidad (una sola fuente de verdad para vistas y menú)
VER_PEDIDOS = [GERENCIA, COMERCIAL, DESPACHO]
EDITAR_PEDIDOS = [GERENCIA, COMERCIAL]
VER_PROGRAMA = [GERENCIA, PISTA, LABORATORIO]
EDITAR_PROGRAMA = [GERENCIA]
VER_CORRIDAS = [GERENCIA, LABORATORIO, PISTA]
CERRAR_CORRIDA = [GERENCIA, LABORATORIO]
REGISTRAR_ENSAYO = [LABORATORIO]
REGISTRAR_PISTA = [PISTA]
USAR_CORTE = [GERENCIA, PISTA, LABORATORIO]
VER_INVENTARIO = [GERENCIA, ALMACEN]
EDITAR_INVENTARIO = [ALMACEN]
ORDENES_COMPRA = [GERENCIA, ALMACEN]
VER_PT = [GERENCIA, COMERCIAL, DESPACHO, ALMACEN]
REGISTRAR_DESPACHO = [DESPACHO]
VER_TABLERO = [GERENCIA, CONSULTA]  # tablero completo y línea base 2025
VER_TABLERO_GESTION = [GERENCIA, CONSULTA, COMERCIAL, LABORATORIO, ALMACEN, PISTA, DESPACHO]  # cada área, sus indicadores
VER_TRAZABILIDAD = [GERENCIA, LABORATORIO, COMERCIAL, CONSULTA]
REPORTE_PROGRAMA = [GERENCIA, PISTA, CONSULTA]
REPORTE_PARTE = [GERENCIA, LABORATORIO, CONSULTA]
REPORTE_KARDEX = [GERENCIA, ALMACEN, CONSULTA]
REPORTE_PEDIDOS = [GERENCIA, COMERCIAL, CONSULTA, DESPACHO]
VER_REPORTES = sorted(set(REPORTE_PROGRAMA + REPORTE_PARTE + REPORTE_KARDEX + REPORTE_PEDIDOS + VER_TRAZABILIDAD))
VER_PARAMETROS = [GERENCIA]
VER_PLAN_MAESTRO = [GERENCIA, CONSULTA]


def roles_de(usuario):
    """Devuelve el conjunto de nombres de rol del usuario."""
    if not usuario.is_authenticated:
        return set()
    if not hasattr(usuario, "_roles_cache"):
        usuario._roles_cache = set(usuario.groups.values_list("name", flat=True))
    return usuario._roles_cache


def tiene_rol(usuario, roles):
    if not usuario.is_authenticated:
        return False
    if usuario.is_superuser:
        return True
    propios = roles_de(usuario)
    return ADMIN in propios or bool(propios.intersection(roles))


def rol_requerido(*roles):
    """Decorador: exige sesión iniciada y pertenecer a uno de los roles."""
    lista = []
    for r in roles:
        lista.extend(r if isinstance(r, (list, tuple, set)) else [r])

    def decorador(vista):
        @wraps(vista)
        @login_required
        def envoltura(request, *args, **kwargs):
            if not tiene_rol(request.user, lista):
                raise PermissionDenied("Su rol no tiene acceso a esta función.")
            return vista(request, *args, **kwargs)

        envoltura.roles_permitidos = lista
        return envoltura

    return decorador
