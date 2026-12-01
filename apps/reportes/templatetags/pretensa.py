from django import template

register = template.Library()


@register.filter
def get(d, clave):
    try:
        return d.get(clave)
    except AttributeError:
        return None


@register.filter
def estado_color(estado):
    return {
        "confirmado": "secondary", "programado": "info", "en_produccion": "primary", "en_patio": "warning", "reservado": "dark",
        "despachado": "success", "programada": "info", "en_proceso": "primary", "cerrada": "success", "anulada": "dark",
        "borrador": "secondary", "aprobado": "success", "pendiente": "warning", "recibida": "success",
    }.get(estado, "secondary")


@register.filter
def neg(valor):
    try:
        return -valor
    except TypeError:
        return valor
