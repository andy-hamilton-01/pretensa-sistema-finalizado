"""Prepara una copia de la base de demostración para capturar evidencias de prueba.

Uso:  DATABASE_URL=sqlite:////ruta/copia.sqlite3 python manage.py shell < docs/pruebas/preparar_evidencias.py
Crea una corrida programada para hoy, un pedido de vigueta atendible de stock y
guarda los identificadores en evidencias_ids.json (junto a la base).
"""
import json
import os
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from apps.catalogo.models import Pista, Producto
from apps.inventario import servicios as inv
from apps.pedidos.models import Cliente, LineaPedido, Pedido
from apps.produccion.models import Corrida, PiezaCorrida

hoy = timezone.localdate()
vp2 = Producto.objects.get(codigo="VP2")
pista = Pista.objects.get(numero=6)
Corrida.objects.filter(codigo__startswith="EV-").delete()
c = Corrida.objects.create(codigo="EV-CIERRE", fecha=hoy, orden=99, pista=pista, producto=vp2, maquina=vp2.familia.maquina,
                           hileras=14, longitud_pista_m=pista.longitud_m, remanente_esperado_m=Decimal("59.40"))
for lon in ("4.50", "4.30"):
    PiezaCorrida.objects.create(corrida=c, longitud_m=Decimal(lon), piezas_por_hilera=12, cantidad_plan=168)

ensayable = Corrida.objects.filter(origen="demo", estado=Corrida.CERRADA, producto__familia__es_vigueta=True).order_by("-fecha").first()

item = max(inv.resumen_pt(solo_viguetas=True), key=lambda x: x["disponible"])
cli, _ = Cliente.objects.get_or_create(codigo="CLI-0063")
Pedido.objects.filter(codigo="SO990100").delete()
p = Pedido.objects.create(codigo="SO990100", cliente=cli, fecha_confirmacion=hoy - timezone.timedelta(days=1),
                          fecha_solicitada=hoy + timezone.timedelta(days=1), fecha_comprometida=hoy + timezone.timedelta(days=1))
LineaPedido.objects.create(pedido=p, producto=item["producto"], longitud_m=item["longitud"], cantidad=28, atender_de_stock=True)

ruta = Path(settings.DATABASES["default"]["NAME"]).with_name("evidencias_ids.json")
ruta.write_text(json.dumps({"cierre": c.pk, "ensayo": ensayable.pk, "despacho": p.pk}))
print("Preparado:", ruta.read_text())
