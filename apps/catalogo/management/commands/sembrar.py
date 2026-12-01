"""
Carga los datos reales del catálogo (brief, sección 8), los roles y los
usuarios de prueba. Con --demo agrega además:

- el registro de producción 2025 (si existe datos/2025_Produccion.xlsm);
- un mes de operación de demostración (oct. 2026): ingresos de materia prima
  con órdenes de compra, corridas cerradas con consumo automático, producto
  terminado, ensayos, pedidos con códigos SO ficticios y despachos.

Los datos de demostración son ficticios y se marcan como tales. No se usan
nombres reales de personas: clientes y proveedores individuales van por código.

Uso:  python manage.py sembrar [--demo]
"""
import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.catalogo.models import (
    PARAMETROS_DEFECTO, CapacidadPlanta, Dosificacion, Familia, Insumo, Maquina, Molde, Parametro, Pista, Producto, Proveedor,
)
from apps.cuentas import roles as R

D = Decimal
CLAVE = "pretensa2026"

USUARIOS = [
    ("admin", R.ADMIN), ("gerencia", R.GERENCIA), ("comercial", R.COMERCIAL), ("laboratorio", R.LABORATORIO),
    ("almacen", R.ALMACEN), ("pista", R.PISTA), ("despacho", R.DESPACHO), ("consulta", R.CONSULTA),
]

# (código, familia, molde, long. mín, long. máx, kg/ml, Bs/ml, hileras, curado h)
PRODUCTOS = [
    ("VP1", "VP", None, "1.00", "4.00", "16.85", "28.40", 14, 7),
    ("VP2", "VP", None, "4.10", "4.70", "17.20", "29.40", 14, 7),
    ("VP3", "VP", None, "4.80", "5.00", "17.20", "30.82", 14, 7),
    ("VP4", "VP", None, "5.10", "5.20", "17.20", "32.17", 14, 7),
    ("VP5", "VP", None, "5.30", "5.70", "17.43", "36.19", 14, 7),
    ("VP6", "VP", None, "5.80", "6.20", "17.43", "38.38", 14, 7),
    ("VP7", "VP", None, "6.40", "7.00", "17.43", "45.31", 14, 7),
    ("VP8", "VP", None, "7.20", "7.60", "18.00", "46.53", 14, 7),
    ("LH 10/60", "LH", "LH 10/60", "1.00", "4.50", "103.0", "184.41", 2, 8),
    ("LH 13/60", "LH", "LH 13/60", "1.00", None, "128.3", "206.16", 2, 8),
    ("LH 16/60", "LH", "LH 16/60", "1.00", "7.20", "143.5", "251.67", 2, 8),
    ("LH 22/60", "LH", "LH 22/60", "1.00", "8.40", "173.5", "272.25", 2, 8),
    ("PMR1", "PM", "PM 14/15", None, "3.80", "44.0", "58.60", 6, 8),
    ("LAM", "LAM", "LAM 6/29", None, None, "31.0", "53.98", 4, 8),
    ("COR 15/39", "COR", "COR 15/39", "1.00", "1.00", "123.0", "110.12", 2, 8),
    ("COR 20/59", "COR", "COR 20/59", "1.00", "1.00", "181.0", "223.33", 2, 8),
]

# m³ de hormigón por ml. Vigueta: dato de planta. Premoldeados: m³ por corrida ÷ (hileras × longitud de pista).
M3_ML = {
    "VP": D("0.007"),
    "LH": (D("18.7") / (2 * D("165"))).quantize(D("0.00001")),
    "PM": (D("17.0") / (6 * D("165"))).quantize(D("0.00001")),
    "LAM": (D("9.7") / (4 * D("184.8"))).quantize(D("0.00001")),
    "COR": None,  # sin dato: se estima por peso (2.400 kg/m³) y queda pendiente
}

# Consumos reales por m³ (septiembre 2026): cemento kg, arena m³, grava m³, aditivo L
DOSIFICACION = {
    "VP": ("357", "0.87", "0.55", "0"),
    "LH": ("481", "0.96", "0.50", "1.0"),
    "PM": ("350", "0.98", "0.49", "1.0"),
    "LAM": ("360", "0.95", "0.47", "1.0"),
}


class Command(BaseCommand):
    help = "Carga catálogo real, roles y usuarios de prueba (y con --demo, datos de demostración)."

    def add_arguments(self, parser):
        parser.add_argument("--demo", action="store_true", help="Agrega el histórico 2025 y un mes de operación de demostración.")
        parser.add_argument("--sin-historico", action="store_true", help="Con --demo, no importa el Excel de 2025.")

    def handle(self, *args, demo=False, sin_historico=False, **opts):
        with transaction.atomic():
            self.catalogo()
            self.usuarios()
        self.stdout.write(self.style.SUCCESS("Catálogo, parámetros, roles y usuarios cargados."))
        if demo:
            ruta = Path(settings.BASE_DIR) / "datos" / "2025_Produccion.xlsm"
            if not sin_historico and ruta.exists():
                call_command("importar_produccion_2025", str(ruta), stdout=self.stdout)
            elif not sin_historico:
                self.stdout.write(self.style.WARNING("No se encontró datos/2025_Produccion.xlsm: se omite el histórico."))
            with transaction.atomic():
                self.demostracion()
            self.stdout.write(self.style.SUCCESS("Datos de demostración cargados."))

    # ------------------------------------------------------------------
    def catalogo(self):
        for clave, (valor, unidad, desc, fuente) in PARAMETROS_DEFECTO.items():
            Parametro.objects.update_or_create(clave=clave, defaults={"valor": D(valor), "unidad": unidad, "descripcion": desc, "fuente": fuente})

        vig, _ = Maquina.objects.update_or_create(codigo="VIG", defaults={
            "nombre": "Viguetera Weiler", "tipo": Maquina.VIGUETERA, "marca": "Weiler", "anio": None, "corridas_max_dia": 3})
        ext, _ = Maquina.objects.update_or_create(codigo="EXT", defaults={
            "nombre": "Extrusora Prensoland", "tipo": Maquina.EXTRUSORA, "marca": "Prensoland", "anio": 1998, "corridas_max_dia": 3})

        familias = {}
        for cod, nombre, es_vig, maq, minimo, pref in [
            # Mínimo técnico por hilera: percentil 5 del registro 2025 (Tabla 4.3 del Capítulo IV)
            ("VP", "Vigueta pretensada", True, vig, "1.70", "5,6,4,3,2,1"),
            ("LH", "Losa hueca", False, ext, "3.75", "1,2,3"),
            ("PM", "Poste", False, ext, "5.67", "1,2,3"),
            ("LAM", "Placa (muros de cerco)", False, ext, "1.70", "7,1,2,3"),
            ("COR", "Cordón de acera", False, ext, "6.50", "1,2,3"),
        ]:
            familias[cod], _ = Familia.objects.update_or_create(codigo=cod, defaults={
                "nombre": nombre, "es_vigueta": es_vig, "maquina": maq, "minimo_tecnico_m": D(minimo), "pistas_preferidas": pref})

        moldes = {}
        for cod in ["LH 10/60", "LH 13/60", "LH 16/60", "LH 22/60", "PM 14/15", "LAM 6/29", "COR 15/39", "COR 20/59"]:
            moldes[cod], _ = Molde.objects.update_or_create(codigo=cod, defaults={"maquina": ext, "descripcion": "Molde de la extrusora"})

        for n in range(1, 8):
            pista, _ = Pista.objects.update_or_create(numero=n, defaults={
                "longitud_m": D("184.8") if n == 7 else D("165"),
                "observacion": {7: "Solo placas"}.get(n, "Viguetas y premoldeados" if n <= 3 else "Viguetas")})
            if n <= 3:
                pista.familias.set(familias.values())
            elif n <= 6:
                pista.familias.set([familias["VP"]])
            else:
                pista.familias.set([familias["LAM"]])

        for cod, fam, molde, lmin, lmax, peso, precio, hil, cur in PRODUCTOS:
            m3 = M3_ML[fam] or (D(peso) / D("2400")).quantize(D("0.00001"))
            Producto.objects.update_or_create(codigo=cod, defaults={
                "nombre": f"{familias[fam].nombre} {cod}", "familia": familias[fam], "molde": moldes.get(molde),
                "longitud_min_m": D(lmin) if lmin else None, "longitud_max_m": D(lmax) if lmax else None,
                "peso_kg_ml": D(peso), "precio_bs_ml": D(precio), "hileras": hil, "curado_h": cur, "m3_por_ml": m3,
                "acero_kg_ml": D("0.578") if fam == "VP" else D("0"),
            })

        insumos = {}
        # Tabla 5.11: demanda anual, plazos por tres puntos (1; 1; 5 días hábiles), lote adoptado del cemento
        # (un camión, 27.660 kg), almacén de unas 40 t y umbrales actuales de la gerencia (Cuadro 5.2).
        for cod, nombre, unidad, precio, anual, plazo, lote, almacen, umbral in [
            ("CEM", "Cemento", "kg", "1.93", "2768535", "2", "27660", "40000", "10000"),
            ("ACE", "Acero de pretensado", "kg", "11.94", "447262", "7", None, None, "2000"),
            ("ARE", "Arena", "m³", "208.50", "6547", "1", None, None, "60"),
            ("GRA", "Grava", "m³", "150.80", "3916", "1", None, None, "60"),
            ("ADI", "Aditivo", "L", None, "1933", "7", None, None, None),
        ]:
            insumos[cod], _ = Insumo.objects.update_or_create(codigo=cod, defaults={
                "nombre": nombre, "unidad": unidad, "precio_unitario": D(precio) if precio else None,
                "consumo_anual_estimado": D(anual), "plazo_reposicion_dias": D(plazo),
                "plazo_min_d": D("1"), "plazo_probable_d": D("1"), "plazo_max_d": D("5"),
                "lote_adoptado": D(lote) if lote else None, "capacidad_almacen": D(almacen) if almacen else None,
                "umbral_gerencia": D(umbral) if umbral else None})
        # Ventas mensuales de vigueta de 2025 (Tabla 3.9), base del pronóstico (Tabla 5.2)
        from apps.produccion.models import VentaMensual

        for mes, ml in enumerate([83401, 76885, 68488, 59002, 74507, 46706, 62925, 44189, 50817, 59332, 62811, 78521], 1):
            VentaMensual.objects.update_or_create(anio=2025, mes=mes, defaults={"ml": D(ml), "origen": VentaMensual.REGISTRO_2025})
        if not CapacidadPlanta.objects.exists():
            CapacidadPlanta.objects.create(
                corridas_dia_planta=None, corridas_dia_viguetera=3, corridas_dia_extrusora=3, vigente_desde=date(2025, 1, 1),
                observacion="Tres corridas diarias por máquina moldeadora, el máximo de 2025 (Tabla 5.3). La empresa declara "
                            "1 corrida por día: pendiente confirmar si es de la planta o de cada máquina (fijar aquí el límite).")

        for fam, (cem, are, gra, adi) in DOSIFICACION.items():
            for cod, cant in (("CEM", cem), ("ARE", are), ("GRA", gra), ("ADI", adi)):
                if D(cant) > 0:
                    Dosificacion.objects.update_or_create(familia=familias[fam], insumo=insumos[cod], defaults={"cantidad_por_m3": D(cant)})

        # Proveedores (registro RMP-REG-001). Las personas naturales se identifican por código.
        for cod, nombre, rubro, insumo, calif, tiempo in [
            ("CEM-01", "SOBOCE", "Cemento", ["CEM"], "95", "55"),
            ("ACE-01", "Ajnota Importaciones", "Acero", ["ACE"], "84", None),
            ("ACE-02", "Proveedor de acero ACE-02", "Acero", ["ACE"], "78", None),
            ("ACE-03", "Importadora Laurent", "Acero", ["ACE"], "56", None),
            ("AGR-01", "Proveedor de agregados AGR-01", "Agregados", ["ARE", "GRA"], "99", None),
            ("AGR-02", "Proveedor de agregados AGR-02", "Agregados", ["ARE", "GRA"], "78", None),
            ("AGR-03", "Proveedor de agregados AGR-03", "Agregados", ["ARE", "GRA"], "73", None),
            ("AGR-04", "Proveedor de agregados AGR-04", "Agregados", ["ARE", "GRA"], "57", None),
            ("ADI-01", "Proveedor de aditivo ADI-01", "Aditivo", ["ADI"], None, None),
        ]:
            p, _ = Proveedor.objects.update_or_create(codigo=cod, defaults={
                "nombre": nombre, "rubro": rubro, "calificacion": D(calif) if calif else None,
                "entrega_a_tiempo": D(tiempo) if tiempo else None})
            p.insumos.set([insumos[i] for i in insumo])

        from apps.inventario.servicios import clasificar_abc

        clasificar_abc(guardar=True)

    def usuarios(self):
        for _, rol in USUARIOS:
            Group.objects.get_or_create(name=rol)
        for usuario, rol in USUARIOS:
            u, creado = User.objects.get_or_create(username=usuario, defaults={"first_name": rol})
            if creado:
                u.set_password(CLAVE)
            u.is_staff = usuario == "admin"
            u.is_superuser = usuario == "admin"
            u.save()
            u.groups.set([Group.objects.get(name=rol)])

    # ------------------------------------------------------------------
    def demostracion(self):
        """Un mes de operación ficticia, generado con las mismas reglas del sistema."""
        from apps.inventario import servicios as inv
        from apps.inventario.models import LoteMateriaPrima, OrdenCompra
        from apps.pedidos import servicios as ped
        from apps.catalogo.calendario import habil_siguiente
        from apps.pedidos.models import CambioFecha, Cliente, Despacho, HistorialEstado, LineaPedido, Pedido
        from apps.produccion import servicios as prod
        from apps.produccion.models import Corrida, Ensayo, PiezaCorrida

        if Pedido.objects.filter(observacion__startswith="Demostración").exists():
            self.stdout.write("Los datos de demostración ya estaban cargados.")
            return
        rnd = random.Random(2026)
        tz = timezone.get_current_timezone()
        hoy = timezone.localdate()
        inicio = hoy - timedelta(days=31)
        u = {n: User.objects.get(username=n) for n, _ in USUARIOS}
        ins = {i.codigo: i for i in Insumo.objects.all()}
        prov = {p.codigo: p for p in Proveedor.objects.all()}
        prods = {p.codigo: p for p in Producto.objects.select_related("familia__maquina", "molde")}
        pistas = {p.numero: p for p in Pista.objects.all()}

        def momento(d, h=9):
            return timezone.make_aware(datetime.combine(d, time(h)), tz)

        # 1) Inventario inicial y órdenes de compra (fecha de pedido → recepción = plazo real)
        for cod, cant in (("CEM", 80000), ("ACE", 30000), ("ARE", 150), ("GRA", 100), ("ADI", 400)):
            inv.ajustar_por_conteo(ins[cod], cant, u["almacen"], "Demostración: conteo inicial")
            LoteMateriaPrima.objects.filter(insumo=ins[cod]).update(fecha_ingreso=inicio - timedelta(days=1))
            ins[cod].movimientos.update(fecha=momento(inicio - timedelta(days=1), 8))
        # insumo: (proveedores, cantidad por orden, cada cuántos días se pide, plazos posibles en días)
        compras = {"CEM": (["CEM-01"], 27500, 2, [1, 2, 2, 3, 4]), "ACE": (["ACE-01", "ACE-02"], 20000, 6, [5, 7, 9]),
                   "ARE": (["AGR-01", "AGR-02"], 36, 1, [1, 1, 2]), "GRA": (["AGR-01", "AGR-03"], 24, 1, [1, 1, 2]),
                   "ADI": (["ADI-01"], 200, 10, [4, 6])}
        recepciones = []  # (fecha de recepción, orden de compra)
        n_oc = 1
        for cod, (pcods, cant, cada, plazos) in compras.items():
            pedido = inicio - timedelta(days=2)
            while pedido < hoy:
                recepcion = pedido + timedelta(days=rnd.choice(plazos))
                oc = OrdenCompra.objects.create(codigo=f"OC-26-{n_oc:03d}", insumo=ins[cod], proveedor=prov[rnd.choice(pcods)],
                                                cantidad=cant, fecha_pedido=pedido, registrado_por=u["gerencia"])
                n_oc += 1
                if recepcion < hoy:
                    recepciones.append((recepcion, oc))
                pedido += timedelta(days=cada)
        recepciones.sort(key=lambda x: (x[0], x[1].pk))

        def recibir_hasta(fecha):
            while recepciones and recepciones[0][0] <= fecha:
                f, oc = recepciones.pop(0)
                lote = inv.registrar_ingreso(oc.insumo, oc.cantidad, u["almacen"], oc.proveedor, f"G-{rnd.randint(10000, 99999)}", f, oc)
                lote.movimientos.update(fecha=momento(f, 7))

        # 2) Pedidos ficticios (códigos SO y clientes por código)
        clientes = [Cliente.objects.get_or_create(codigo=f"CLI-{n:04d}", defaults={"segmento": s})[0]
                    for n, s in [(17, "Constructora"), (42, "Constructora"), (58, "Particular"), (63, "Distribuidor"),
                                 (71, "Particular"), (88, "Constructora"), (95, "Distribuidor")]]
        so = [131790]

        def nuevo_pedido(dia, lineas, solicitada_dias, cliente=None):
            so[0] += rnd.randint(3, 9)
            p = Pedido.objects.create(codigo=f"SO{so[0]}", cliente=cliente or rnd.choice(clientes), fecha_confirmacion=dia,
                                      fecha_solicitada=dia + timedelta(days=solicitada_dias), creado_por=u["comercial"],
                                      observacion="Demostración (dato ficticio)")
            for cod, lon, cant in lineas:
                LineaPedido.objects.create(pedido=p, producto=prods[cod], longitud_m=D(str(lon)), cantidad=cant)
            return p

        # 3) Un mes de producción: cada día hábil 2–3 corridas de vigueta y, a veces, una de premoldeado
        vp_longitudes = {"VP1": [2.5, 3.0, 3.5, 3.8, 4.0], "VP2": [4.2, 4.3, 4.5, 4.7], "VP3": [4.8, 5.0], "VP5": [5.5]}
        orden = 0
        ultimo_lh = "LH 16/60"
        dia = inicio
        pedidos_mes = []
        while dia < hoy:
            recibir_hasta(dia)
            if dia.weekday() == 6:
                dia += timedelta(days=1)
                continue
            # pedidos del día (viguetas de stock y algún premoldeado)
            if dia.weekday() == 1:
                lh = ultimo_lh = rnd.choice(["LH 16/60", "LH 10/60"])
                pedidos_mes.append(nuevo_pedido(dia, [(lh, 4.33, 20), (lh, 3.93, 10)], 15))
            usadas = []
            n_vp = 2 if dia.weekday() == 5 else rnd.choice([2, 3])
            for k in range(n_vp):
                cod = rnd.choice(["VP1", "VP1", "VP2", "VP2", "VP3", "VP5"])
                pista = [p for p in (5, 6, 4, 3) if p not in usadas][0]
                usadas.append(pista)
                self._corrida_demo(dia, pista, prods[cod], vp_longitudes[cod], orden, u, rnd)
                orden += 1
            if dia.weekday() in (1, 3):
                cod = "LAM" if dia.weekday() == 1 else ultimo_lh
                pista = 7 if cod == "LAM" else 1
                largos = [2.5, 3.0] if cod == "LAM" else [4.33, 3.93, 4.25, 4.01]
                self._corrida_demo(dia, pista, prods[cod], largos, orden, u, rnd)
                orden += 1
            # ventas de vigueta del día, atendidas de stock (plazo comercial de 24 h)
            existencias = sorted(inv.resumen_pt(solo_viguetas=True), key=lambda x: -x["disponible"])[:8]
            for item in rnd.sample(existencias, min(5, len(existencias))):
                cant = int(item["disponible"] * rnd.uniform(0.3, 0.75)) // 14 * 14
                if cant < 14:
                    continue
                pv = nuevo_pedido(dia, [(item["producto"].codigo, item["longitud"], cant)], 1)
                pv.lineas.update(atender_de_stock=True)
                pv.fecha_comprometida = habil_siguiente(dia)  # regla 1: vigueta con existencia
                pv.save()
                HistorialEstado.objects.create(pedido=pv, estado=Pedido.CONFIRMADO, usuario=u["comercial"],
                                               fecha=momento(dia, 10))
                ped.reservar(pv, u["comercial"])
                pv.historial.filter(estado=Pedido.RESERVADO).update(fecha=momento(dia, 10))
                entrega = dia + timedelta(days=rnd.choice([0, 1, 1, 1, 1, 1, 2, 3]))
                if entrega < hoy:
                    ped.registrar_despacho(pv, {l.pk: l.cantidad for l in pv.lineas.all()}, u["despacho"], entrega, "Placa demo")
            dia += timedelta(days=1)

        # Ensayos de las corridas cerradas del mes (24 h, 7 d y 28 d cuando corresponde)
        for c in Corrida.objects.filter(origen="demo").select_related("producto__familia"):
            base = 32.5 if c.producto.familia.es_vigueta else 30
            for edad, dias, factor in (("7d", 7, 0.85), ("28d", 28, 1.0)):  # el de 24 h se registró al cortar
                fecha = c.fecha + timedelta(days=dias)
                if fecha <= hoy:
                    Ensayo.objects.create(corrida=c, edad=edad, fecha=fecha, registrado_por=u["laboratorio"],
                                          resistencia_mpa=D(str(round(rnd.gauss(base * factor, 2.6), 2))))

        # 4) Pedidos de losa del mes: promesa de 15 días, asignación a la corrida de losa y despacho
        for p in pedidos_mes:
            p.fecha_comprometida = p.fecha_confirmacion + timedelta(days=15)
            p.save()
        # Los pedidos de losa del mes: se asignan a la corrida de losa más cercana posterior y se despachan
        for p in [p for p in pedidos_mes if not p.lineas.first().producto.familia.es_vigueta]:
            for l in p.lineas.all():
                c = Corrida.objects.filter(origen="demo", producto=l.producto, fecha__gte=p.fecha_confirmacion).order_by("fecha").first()
                if not c:
                    continue
                pieza = c.piezas.filter(longitud_m=l.longitud_m, linea_pedido__isnull=True).first()
                if pieza and (pieza.cantidad_real or 0) >= l.cantidad:
                    pieza.linea_pedido = l
                    pieza.save()
            p.actualizar_estado(usuario=u["laboratorio"])
            if p.estado == Pedido.EN_PATIO:
                ped.reservar(p, u["comercial"])
            if p.estado == Pedido.RESERVADO and p.fecha_comprometida < hoy:
                try:
                    ped.registrar_despacho(p, {l.pk: l.cantidad for l in p.lineas.all()}, u["despacho"],
                                           min(p.fecha_comprometida + timedelta(days=rnd.choice([0, 0, 3])), hoy), "Placa demo")
                except Exception:
                    pass

        # 5) Pedidos abiertos para demostrar la promesa de entrega y la programación
        p96 = nuevo_pedido(hoy - timedelta(days=1), [("LH 16/60", 4.50, 2), ("LH 16/60", 4.33, 26), ("LH 16/60", 4.25, 12),
                                                     ("LH 16/60", 4.01, 13), ("LH 16/60", 3.93, 7), ("LH 16/60", 3.46, 2),
                                                     ("LH 16/60", 2.90, 1)], 15, clientes[1])
        p96.observacion = "Demostración: líneas del pedido de producción P96 (caso real de corte)"
        p96.save()
        abiertos = [
            p96,
            nuevo_pedido(hoy - timedelta(days=1), [("LH 10/60", 3.80, 24), ("LH 10/60", 3.20, 16)], 15),
            nuevo_pedido(hoy, [("LH 22/60", 6.40, 18)], 20),
            nuevo_pedido(hoy, [("PMR1", 3.80, 60)], 12),
            nuevo_pedido(hoy, [("LAM", 2.50, 120), ("LAM", 3.00, 40)], 10),
            nuevo_pedido(hoy, [("VP6", 6.00, 84), ("VP7", 6.60, 56)], 3),
            nuevo_pedido(hoy, [("VP2", 4.30, 28)], 1),
        ]
        for p in abiertos:
            ped.comprometer(p)
        # 6) Seguimiento del Capítulo V: venta real de septiembre de 2026 (ocho corridas, apartado 3.3.4), venta
        #    del mes anterior desde los despachos, cambios con el método estandarizado y un muestreo de la cuadrilla
        from apps.produccion import planificacion
        from apps.produccion.models import EventoCambio, MuestreoCuadrilla, VentaMensual

        VentaMensual.objects.update_or_create(anio=2026, mes=9, defaults={
            "ml": D("18200"), "origen": VentaMensual.MANUAL, "registrado_por": u["gerencia"]})
        anterior = (hoy.replace(day=1) - timedelta(days=1))
        if (anterior.year, anterior.month) != (2026, 9):
            VentaMensual.objects.update_or_create(anio=anterior.year, mes=anterior.month, defaults={
                "ml": planificacion.venta_del_mes_desde_despachos(anterior.year, anterior.month) or D("1"),
                "origen": VentaMensual.SISTEMA, "registrado_por": u["gerencia"]})
        for k, (pista_n, tipo, minutos) in enumerate([(1, "v_e", 36), (2, "e_v", 27), (1, "molde", 19), (3, "v_e", 31),
                                                      (2, "molde", 16), (1, "e_v", 25)]):
            fin = momento(hoy - timedelta(days=24 - 4 * k), 8) + timedelta(minutes=minutos)
            EventoCambio.objects.create(
                pista=pistas[pista_n], tipo=EventoCambio.MOLDE if tipo == "molde" else EventoCambio.MAQUINA, tipo_cambio=tipo,
                sentido=dict(EventoCambio.TIPOS_CAMBIO)[tipo], inicio=fin - timedelta(minutes=minutos), fin=fin,
                pista_limpia=True, molde_correcto=True, ganchos_colocados=True, cargador_reservado=k != 3,
                registrado_por=u["pista"], observacion="Demostración (dato ficticio)")
        MuestreoCuadrilla.objects.create(fecha=hoy - timedelta(days=10), minutos_operacion=D("118"), minutos_totales=D("215"),
                                         registrado_por=u["gerencia"], observacion="Demostración (dato ficticio)")
        # Un pedido de losa confirmado hace 20 días que sigue sin despachar (aparece como atrasado)
        atrasado = nuevo_pedido(hoy - timedelta(days=20), [("LH 13/60", 5.10, 30)], 15)
        atrasado.fecha_comprometida = atrasado.fecha_confirmacion + timedelta(days=15)
        atrasado.save()
        HistorialEstado.objects.create(pedido=atrasado, estado=Pedido.CONFIRMADO, usuario=u["comercial"],
                                       fecha=momento(atrasado.fecha_confirmacion, 10))
        # Su corrida quedó programada para ayer y no se inició: genera la alerta de riesgo del día
        ayer = hoy - timedelta(days=1)
        c = Corrida.objects.create(codigo=f"C{ayer:%y%m%d}-2", fecha=ayer, orden=999, pista=pistas[2], producto=prods["LH 13/60"],
                                   maquina=prods["LH 13/60"].familia.maquina, molde=prods["LH 13/60"].molde, hileras=2,
                                   longitud_pista_m=pistas[2].longitud_m, origen="demo", observacion="Demostración (dato ficticio)")
        linea = atrasado.lineas.get()
        PiezaCorrida.objects.create(corrida=c, longitud_m=linea.longitud_m, piezas_por_hilera=15, cantidad_plan=30, linea_pedido=linea)
        atrasado.actualizar_estado(usuario=u["gerencia"])
        ped.cambiar_fecha(atrasado, habil_siguiente(hoy + timedelta(days=2)), CambioFecha.CORRIDA_NO_INICIADA,
                          "Demostración: la corrida programada no se inició", u["comercial"])

    def _corrida_demo(self, dia, num_pista, producto, longitudes, orden, u, rnd):
        """Crea y cierra una corrida con el mismo servicio que usa el laboratorio."""
        from apps.optimizacion import corte
        from apps.produccion import servicios as prod
        from apps.produccion.models import Corrida, PiezaCorrida

        pista = Pista.objects.get(numero=num_pista)
        h = producto.hileras
        if producto.familia.codigo == "LH":  # cubre los pedidos de losa de la semana (4,33 × 20 y 3,93 × 10)
            por_hilera = {4.33: rnd.randint(11, 13), 3.93: rnd.randint(6, 8), 4.25: rnd.randint(3, 5), 4.01: rnd.randint(3, 5)}
            demandas = [corte.Demanda(l, h * por_hilera.get(l, 4)) for l in longitudes]
        else:
            demandas = [corte.Demanda(l, h * rnd.randint(4, 12)) for l in longitudes]
        res = corte.resolver(demandas, float(pista.longitud_m), h, float(producto.familia.minimo_tecnico_m), metodo="ffd")
        patron = res.corridas[0]
        # La asignación de la gerencia se completa con la regla de combinación (apartado 5.2.1.3)
        from apps.optimizacion import regla_corte

        if not hasattr(self, "_alta"):
            self._alta = prod.alta_rotacion(2025) or [2.5, 3.0, 3.5, 4.0, 4.3, 4.5, 5.0]
        filas = {}
        for fila in patron.filas():
            filas[fila["longitud"]] = filas.get(fila["longitud"], 0) + fila["por_hilera"]
        r = regla_corte.ajuste_por_regla(filas, float(pista.longitud_m), producto.familia.minimo_tecnico_m, h,
                                         producto.familia.es_vigueta, self._alta, estandar=longitudes)
        c = Corrida.objects.create(
            codigo=f"C{dia:%y%m%d}-{num_pista}", fecha=dia, orden=orden, pista=pista, producto=producto,
            maquina=producto.familia.maquina, molde=producto.molde, hileras=h, longitud_pista_m=pista.longitud_m,
            remanente_esperado_m=D(str(r.remanente_despues_m)), origen="demo", observacion="Demostración (dato ficticio)",
        )
        cambios = r.cambios_por_longitud()
        for l_mm, n in sorted(r.filas_despues.items(), reverse=True):
            PiezaCorrida.objects.create(corrida=c, longitud_m=D(l_mm) / 1000, piezas_por_hilera=n, cantidad_plan=n * h,
                                        es_relleno=l_mm / 1000 not in filas, ajuste_regla=cambios.get(l_mm, 0))
        # El remanente medido puede ser algo menor que el teórico (ancho de los cortes), nunca mayor ni bajo el mínimo:
        # piezas + remanente no pueden superar la pista.
        real = max(float(producto.familia.minimo_tecnico_m), r.remanente_despues_m + rnd.choice([0, 0, 0, -0.02, -0.05]))
        real = min(real, r.remanente_despues_m)
        ubic = rnd.choice(["F1", "F2", "F3", "F5", "F6"]) if producto.familia.es_vigueta else "F4"
        from apps.inventario.servicios import SaldoInsuficiente, registrar_ingreso

        transferencia = D(str(round(max(21.5, rnd.gauss(24.5, 1.5)), 1)))  # ensayo de 24 h conforme para destensar
        try:
            prod.cerrar_corrida(c, {}, D(str(round(real, 2))), u["laboratorio"], ubic, resistencia_transferencia=transferencia)
        except SaldoInsuficiente:
            # compra de urgencia (sin orden previa), tal como ocurre hoy en la planta
            consumo, _ = prod.consumo_de_corrida(c)
            for insumo, cant in consumo.items():
                registrar_ingreso(insumo, cant * 2, u["almacen"], None, "Compra de urgencia", dia)
            prod.cerrar_corrida(c, {}, D(str(round(real, 2))), u["laboratorio"], ubic, resistencia_transferencia=transferencia)
        c.ensayos.filter(edad="24h").update(fecha=dia, registrado_por=u["laboratorio"])
        momento = timezone.make_aware(datetime.combine(dia, time(17)))
        Corrida.objects.filter(pk=c.pk).update(cerrada_en=momento, inicio_vaciado=momento - timedelta(hours=7),
                                               fin_vaciado=momento - timedelta(hours=5))
        from apps.inventario.models import MovimientoInventario, MovimientoProductoTerminado

        MovimientoInventario.objects.filter(corrida=c).update(fecha=momento)
        MovimientoProductoTerminado.objects.filter(corrida=c).update(fecha=momento)
