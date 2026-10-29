"""Guarda el usuario de la petición en curso para el registro de auditoría."""
import threading

_local = threading.local()


def usuario_actual():
    return getattr(_local, "usuario", None)


class UsuarioActualMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        _local.usuario = getattr(request, "user", None)
        try:
            return self.get_response(request)
        finally:
            _local.usuario = None
