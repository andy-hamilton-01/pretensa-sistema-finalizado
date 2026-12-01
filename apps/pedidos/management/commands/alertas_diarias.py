"""Emite las alertas de riesgo del día (programable con el Programador de tareas o cron)."""
from django.core.management.base import BaseCommand

from apps.pedidos import servicios


class Command(BaseCommand):
    help = "Lista las alertas de riesgo de los pedidos (materia prima, corrida no iniciada, ensayo de transferencia)."

    def handle(self, *args, **opts):
        alertas = servicios.alertas_pedidos()
        for a in alertas:
            self.stdout.write(f"{a['pedido'].codigo} [{a['tipo']}] {a['texto']}")
        self.stdout.write(self.style.SUCCESS(f"{len(alertas)} alerta(s) para el área comercial."))
