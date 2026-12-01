from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.catalogo.models import Insumo, def_entero
from apps.cuentas import roles as R
from apps.inventario import servicios as inv
from apps.inventario.models import MovimientoInventario, MovimientoProductoTerminado
from apps.pedidos.models import Pedido
from apps.produccion.models import Corrida, EventoCambio, ProgramaProduccion

from . import generadores as gen
from . import indicadores


def _fecha(texto, defecto):
    try:
        return timezone.datetime.fromisoformat(texto).date() if texto else defecto
    except ValueError:
        return defecto


def prohibido(request, exception=None):
    return render(request, "403.html", {"mensaje": str(exception or "")}, status=403)


@login_required  # BUG-15: un usuario sin rol recibía 403 en su propio inicio (sin explicación)
def inicio(request):
    hoy = timezone.localdate()
    u = request.user
    tarjetas = []
    if R.tiene_rol(u, R.VER_PEDIDOS):
        abiertos = list(Pedido.objects.exclude(estado=Pedido.DESPACHADO))
        tarjetas.append(("Pedidos abiertos", len(abiertos), "pedidos:lista", "receipt", ""))
        tarjetas.append(("Pedidos atrasados", sum(1 for p in abiertos if p.atrasado), "pedidos:lista", "exclamation-triangle", "?atrasados=1"))
    if R.tiene_rol(u, R.EDITAR_PEDIDOS):
        from apps.pedidos import servicios as ped

        tarjetas.append(("Alertas de riesgo de pedidos", len(ped.alertas_pedidos(hoy)), "pedidos:alertas", "bell", ""))
        tarjetas.append(("Pedidos en patio por reservar", Pedido.objects.filter(estado=Pedido.EN_PATIO).count(),
                         "pedidos:lista", "bookmark-check", "?estado=en_patio"))
    if R.tiene_rol(u, R.VER_PROGRAMA):
        tarjetas.append(("Corridas programadas hoy", Corrida.objects.filter(fecha=hoy).exclude(estado=Corrida.ANULADA).count(),
                         "produccion:programa_dia", "list-check", ""))
    if R.tiene_rol(u, R.CERRAR_CORRIDA):
        tarjetas.append(("Corridas por cerrar", Corrida.objects.filter(estado__in=[Corrida.PROGRAMADA, Corrida.EN_PROCESO], fecha__lte=hoy).count(),
                         "produccion:corridas", "clipboard-check", "?estado=en_proceso"))
    if R.tiene_rol(u, R.VER_INVENTARIO):
        alertas = sum(1 for i in Insumo.objects.all() if inv.politica_insumo(i)["alerta"])
        tarjetas.append(("Insumos bajo el punto de reorden", alertas, "inventario:insumos", "box-seam", ""))
    if R.tiene_rol(u, R.VER_PT):
        tarjetas.append(("Longitudes bajo su punto de reorden", sum(1 for p in inv.resumen_pt() if p["alerta"]), "inventario:pt", "grid-3x3", ""))
    if R.tiene_rol(u, R.REGISTRAR_DESPACHO):
        tarjetas.append(("Pedidos por despachar", Pedido.objects.filter(estado=Pedido.RESERVADO).count(), "pedidos:despachos", "truck", ""))
    if R.tiene_rol(u, R.VER_PLAN_MAESTRO):
        from apps.produccion import planificacion

        try:
            seg = planificacion.seguimiento()
            ts = round(seg["actual"]["TS"], 2)
            tarjetas.append(("Señal de rastreo del pronóstico" + (" — revise el nivel" if seg["alerta"] else ""),
                             ts, "produccion:maestro", "graph-up-arrow", ""))
        except ValueError:
            pass
    if R.tiene_rol(u, R.VER_TABLERO):  # BUG-15: Gerencia General no tenía ninguna tarjeta
        from apps.pedidos import servicios as ped

        cumplimiento = ped.indicadores_cumplimiento()["pct_comprometida"]
        tarjetas.append(("Pedidos a tiempo (%)", "—" if cumplimiento is None else cumplimiento, "reportes:tablero", "speedometer2", ""))
        tarjetas.append(("Corridas cerradas este mes", Corrida.objects.filter(estado=Corrida.CERRADA, fecha__year=hoy.year,
                                                                               fecha__month=hoy.month).count(), "reportes:tablero", "bar-chart", ""))
    sin_rol = not R.roles_de(u) and not u.is_superuser
    return render(request, "inicio.html", {"tarjetas": tarjetas, "hoy": hoy, "sin_rol": sin_rol})


# ---------------------------------------------------------------------------
# Tablero
# ---------------------------------------------------------------------------

def _anios():
    return sorted({d.year for d in Corrida.objects.dates("fecha", "year")} | {timezone.localdate().year}, reverse=True)


@R.rol_requerido(R.VER_TABLERO_GESTION)
def tablero(request):
    """Tablero de indicadores de gestión (Tabla 5.14): 13 indicadores con semáforo y evolución de 12 meses."""
    from apps.reportes import tablero as tab

    hoy = timezone.localdate()
    texto = request.GET.get("mes", "")
    try:
        anio, mes = (int(x) for x in texto.split("-")) if texto else (hoy.year, hoy.month)
        date(anio, mes, 1)
    except (ValueError, TypeError):
        messages.warning(request, f"El mes «{texto}» no es válido (use AAAA-MM): se muestra el mes en curso.")
        anio, mes = hoy.year, hoy.month
    datos = tab.tablero_gestion(anio, mes, request.user)
    if request.GET.get("exportar") == "xlsx":
        encabezado, filas = tab.exportar_filas(datos)
        return gen.excel(f"tablero_{anio}_{mes:02d}", [("Indicadores", encabezado, filas)])
    graficos = {str(f["ind"].numero): f["serie"] for f in datos["filas"]}
    return render(request, "reportes/tablero_gestion.html", {
        "d": datos, "mes_txt": f"{anio}-{mes:02d}", "graficos": graficos, "completo": R.tiene_rol(request.user, R.VER_TABLERO),
    })


@R.rol_requerido(R.VER_TABLERO)
def linea_base(request):
    """Diagnóstico de la gestión 2025 (pestaña «Línea base 2025» del tablero)."""
    anios = _anios()
    anio = def_entero(request.GET.get("anio"), 2025 if 2025 in anios else anios[0])  # BUG-04: año mal escrito
    datos = indicadores.tablero(anio)
    if request.GET.get("exportar") == "xlsx":
        return _tablero_excel(datos)
    return render(request, "reportes/tablero.html", {"d": datos, "anios": anios, "anio": anio})





def _tablero_excel(d):
    rem = d["rem"]
    hojas = [
        ("Remanente por familia", ["Familia", "Registros", "ml efectivos", "Remanente (m)", "% de lo producido",
                                   "Mínimo técnico (m/hilera)", "Evitable (m)", "% evitable"],
         [[f["codigo"], f["registros"], f["ml"], f["rem"], round(float(f["pct"]), 2), f["minimo"], f["evit"],
           round(float(f["pct_evit"]), 1)] for f in rem["filas"]]),
        ("Remanente por mes", ["Mes", "ml efectivos", "Remanente (m)", "%", "Evitable (m)"],
         [[m["mes"], m["ml"], m["rem"], round(m["pct"], 2), m["evit"]] for m in rem["meses"]]),
        ("Cambios", ["Recurso", "Corridas", "Reales", "Mínimos", "Evitables", "Horas evitables"],
         [[f"Pista {p['pista']}", p["corridas"], p["reales"], p["minimos"], p["evitables"], p["horas_evitables"]]
          for p in d["cambios"]["por_pista"]] +
         [["Subtotal máquina", d["cambios"]["maquina"]["corridas"], d["cambios"]["maquina"]["reales"],
           d["cambios"]["maquina"]["minimos"], d["cambios"]["maquina"]["evitables"], d["cambios"]["maquina"]["horas_evitables"]],
          ["Moldes extrusora", d["cambios"]["molde"]["corridas"], d["cambios"]["molde"]["reales"],
           d["cambios"]["molde"]["minimos"], d["cambios"]["molde"]["evitables"], d["cambios"]["molde"]["horas_evitables"]]]),
        ("Existencias", ["Insumo", "Clase", "Saldo", "d/día", "SS", "ROP o umbral", "Cobertura (días)", "Alerta"],
         [[i["insumo"].nombre, i["clase"], round(i["saldo"], 2), round(i["d"], 2), round(i["SS"], 2) if i["SS"] else None,
           round(i["ROP"], 2) if i["ROP"] is not None else i["umbral"],
           round(i["cobertura_dias"], 1) if i["cobertura_dias"] else None, "Sí" if i["alerta"] else "No"]
          for i in d["existencias"]["insumos"]]),
        ("Valor", ["Concepto", "Bs"], [["Remanente total valorizado", d["valor"]["remanente"]],
                                       ["Remanente evitable", d["valor"]["remanente_evitable"]],
                                       ["Horas de cambio evitables", d["valor"]["cambios_evitables"]],
                                       ["Total evitable", d["valor"]["total_evitable"]]]),
    ]
    return gen.excel(f"tablero_{d['anio']}", hojas)


# ---------------------------------------------------------------------------
# Reportes
# ---------------------------------------------------------------------------

@R.rol_requerido(R.VER_REPORTES)
def indice(request):
    hoy = timezone.localdate()
    u = request.user
    return render(request, "reportes/indice.html", {
        "hoy": hoy, "lunes": hoy - timedelta(days=hoy.weekday()), "programas": ProgramaProduccion.objects.all()[:10],
        "insumos": Insumo.objects.all(),
        "fecha_parte": Corrida.objects.filter(estado=Corrida.CERRADA).order_by("-fecha").values_list("fecha", flat=True).first() or hoy,
        "ver_programa": R.tiene_rol(u, R.REPORTE_PROGRAMA), "ver_parte": R.tiene_rol(u, R.REPORTE_PARTE),
        "ver_kardex": R.tiene_rol(u, R.REPORTE_KARDEX), "ver_pedidos": R.tiene_rol(u, R.REPORTE_PEDIDOS),
        "ver_traza": R.tiene_rol(u, R.VER_TRAZABILIDAD), "ver_tablero": R.tiene_rol(u, R.VER_TABLERO),
    })


def _patron(c):
    partes = []
    for p in c.piezas.all():
        destino = p.linea_pedido.pedido.codigo if p.linea_pedido_id else ("relleno a stock" if p.es_relleno else "stock")
        cabeza = f"{p.longitud_m} m × {p.piezas_por_hilera}/hil:" if p.piezas_por_hilera else "&nbsp;&nbsp;↳"
        partes.append(f"{cabeza} {p.cantidad_plan} ({destino})")
    return "<br/>".join(partes)


@R.rol_requerido(R.REPORTE_PROGRAMA)
def programa_pdf(request):
    desde = _fecha(request.GET.get("desde"), timezone.localdate())
    hasta = _fecha(request.GET.get("hasta"), desde + timedelta(days=6))
    qs = Corrida.objects.filter(fecha__range=(desde, hasta)).exclude(estado=Corrida.ANULADA) \
        .select_related("pista", "producto", "programa").prefetch_related("piezas__linea_pedido__pedido").order_by("fecha", "pista__numero")
    filas = [[f"{c.fecha:%d/%m/%Y}", c.pista.numero, c.producto.codigo, c.hileras, c.get_estado_display(), _patron(c),
              c.remanente_esperado_m, c.programa.nombre if c.programa else "—"] for c in qs]
    return gen.pdf(f"programa_{desde:%Y%m%d}", "Programa de producción",
                   [{"encabezado": ["Fecha", "Pista", "Producto", "Hil.", "Estado", "Patrón de corte y pedido asignado",
                                    "Rem. esperado (m/hil)", "Programa"], "filas": filas}],
                   f"Del {desde:%d/%m/%Y} al {hasta:%d/%m/%Y}", horizontal=True)


@R.rol_requerido(R.REPORTE_PARTE)
def parte_diario(request):
    fecha = _fecha(request.GET.get("fecha"), timezone.localdate())
    qs = Corrida.objects.filter(fecha=fecha).exclude(estado=Corrida.ANULADA) \
        .select_related("pista", "producto").prefetch_related("piezas__linea_pedido__pedido").order_by("pista__numero", "orden")
    cambios = EventoCambio.objects.filter(inicio__date=fecha).select_related("pista")
    filas = [[c.codigo, c.pista.numero, c.producto.codigo, c.get_estado_display(), c.hileras, c.piezas_real or c.piezas_plan,
              c.ml_efectivos, c.remanente_por_hilera_m, c.remanente_total_m, c.remanente_evitable_m] for c in qs]
    fcambios = [[e.pista.numero, e.get_tipo_display(), e.sentido, f"{timezone.localtime(e.inicio):%H:%M}",
                 f"{timezone.localtime(e.fin):%H:%M}", e.duracion_h] for e in cambios]
    piezas = [[c.codigo, p.longitud_m, p.cantidad_real if p.cantidad_real is not None else p.cantidad_plan,
               p.linea_pedido.pedido.codigo if p.linea_pedido_id else "stock", p.ubicacion] for c in qs for p in c.piezas.all()]
    enc = ["Corrida", "Pista", "Producto", "Estado", "Hileras", "Piezas", "ml efectivos", "Rem./hilera", "Rem. total", "Evitable"]
    if request.GET.get("formato") == "xlsx":
        return gen.excel(f"parte_{fecha:%Y%m%d}", [("Corridas", enc, filas),
                                                   ("Piezas", ["Corrida", "Longitud", "Piezas", "Pedido", "Ubicación"], piezas),
                                                   ("Cambios", ["Pista", "Tipo", "Sentido", "Inicio", "Fin", "Horas"], fcambios)])
    return gen.pdf(f"parte_{fecha:%Y%m%d}", "Parte diario de producción", [
        {"titulo": "Corridas", "encabezado": enc, "filas": filas},
        {"titulo": "Piezas cortadas", "encabezado": ["Corrida", "Longitud (m)", "Piezas", "Pedido", "Ubicación"], "filas": piezas},
        {"titulo": "Cambios de máquina y de molde", "encabezado": ["Pista", "Tipo", "Sentido", "Inicio", "Fin", "Horas"], "filas": fcambios},
    ], f"Fecha: {fecha:%d/%m/%Y}. Reemplaza la transcripción del cuaderno de turno.", horizontal=True)


@R.rol_requerido(R.REPORTE_KARDEX)
def kardex_mp(request):
    hojas = []
    insumos = Insumo.objects.all()
    if request.GET.get("insumo"):
        insumos = insumos.filter(pk=request.GET["insumo"])
    for ins in insumos:
        movs = MovimientoInventario.objects.filter(insumo=ins).select_related("lote", "corrida", "usuario").order_by("fecha", "id")
        filas = [[timezone.localtime(m.fecha).strftime("%d/%m/%Y %H:%M"), m.get_tipo_display(), m.lote.codigo if m.lote else "",
                  m.corrida.codigo if m.corrida else "", m.cantidad if m.cantidad > 0 else None,
                  -m.cantidad if m.cantidad < 0 else None, m.saldo_resultante, m.usuario.username if m.usuario else "", m.observacion]
                 for m in movs]
        hojas.append((ins.nombre, ["Fecha", "Tipo", "Lote", "Corrida", "Entrada", "Salida", "Saldo", "Usuario", "Observación"], filas))
        lotes = [[l.codigo, f"{l.fecha_ingreso:%d/%m/%Y}", l.proveedor.nombre if l.proveedor else "", l.guia, l.cantidad, l.saldo]
                 for l in ins.lotes.select_related("proveedor")]
        hojas.append((f"Lotes {ins.codigo}", ["Lote", "Ingreso", "Proveedor", "Guía", "Cantidad", "Saldo"], lotes))
    return gen.excel("kardex_materia_prima", hojas)


@R.rol_requerido(R.REPORTE_KARDEX)
def kardex_pt(request):
    movs = MovimientoProductoTerminado.objects.select_related("producto", "corrida", "despacho__pedido", "usuario").order_by("fecha", "id")
    filas = [[timezone.localtime(m.fecha).strftime("%d/%m/%Y %H:%M"), m.producto.codigo, m.longitud_m, m.ubicacion,
              m.get_tipo_display(), m.cantidad if m.cantidad > 0 else None, -m.cantidad if m.cantidad < 0 else None,
              m.saldo_resultante, m.corrida.codigo if m.corrida else "", m.despacho.pedido.codigo if m.despacho else "",
              m.usuario.username if m.usuario else ""] for m in movs]
    saldo = [[p["producto"].codigo, p["longitud"], p["saldo"], p["reservado"], p["disponible"], p["emergencia"],
              "Sí" if p["alerta"] else "No", ", ".join(f"{k}: {v}" for k, v in sorted(p["ubicaciones"].items()))]
             for p in inv.resumen_pt()]
    return gen.excel("kardex_producto_terminado", [
        ("Saldos", ["Producto", "Longitud", "Saldo", "Reservado", "Disponible", "Stock emergencia", "Alerta", "Ubicaciones"], saldo),
        ("Movimientos", ["Fecha", "Producto", "Longitud", "Ubicación", "Tipo", "Entrada", "Salida", "Saldo (prod×long)",
                         "Corrida", "Pedido", "Usuario"], filas)])


@R.rol_requerido(R.REPORTE_PEDIDOS)
def pedidos_pdf(request):
    solo_atrasados = request.GET.get("atrasados") == "1"
    qs = Pedido.objects.select_related("cliente").prefetch_related("lineas", "despachos")
    pedidos = [p for p in qs if p.atrasado] if solo_atrasados else [p for p in qs.exclude(estado=Pedido.DESPACHADO)]
    filas = [[p.codigo, p.cliente.codigo, f"{p.fecha_confirmacion:%d/%m/%Y}", f"{p.fecha_solicitada:%d/%m/%Y}",
              f"{p.fecha_comprometida:%d/%m/%Y}" if p.fecha_comprometida else "—", p.get_estado_display(), p.piezas,
              p.metros, p.dias_atraso() or ""] for p in pedidos]
    titulo = "Pedidos atrasados" if solo_atrasados else "Estado de pedidos abiertos"
    return gen.pdf("pedidos_atrasados" if solo_atrasados else "estado_pedidos", titulo, [{
        "encabezado": ["Pedido", "Cliente", "Confirmación", "Solicitada", "Comprometida", "Estado", "Piezas", "ml", "Días de atraso"],
        "filas": filas}], f"{len(filas)} pedidos", horizontal=True)


# ---------------------------------------------------------------------------
# Trazabilidad: pedido → corridas → lotes → ensayos
# ---------------------------------------------------------------------------

def _traza_corrida(c):
    return {
        "corrida": c,
        "lotes": c.consumos.select_related("insumo", "lote__proveedor"),
        "ensayos": c.ensayos.all(),
        "piezas": c.piezas.select_related("linea_pedido__pedido"),
    }


@R.rol_requerido(R.VER_TRAZABILIDAD)
def trazabilidad(request):
    q = (request.GET.get("q") or "").strip().upper()
    pedido, trazas = None, []
    if q:
        pedido = Pedido.objects.filter(codigo=q).first()
        if pedido:
            corridas = Corrida.objects.filter(piezas__linea_pedido__pedido=pedido).distinct()
        else:
            corridas = Corrida.objects.filter(Q(codigo__iexact=q) | Q(pk=int(q)) if q.isdigit() else Q(codigo__iexact=q))
        trazas = [_traza_corrida(c) for c in corridas.select_related("pista", "producto")]
        if request.GET.get("formato") == "pdf" and (pedido or trazas):
            return _traza_pdf(q, pedido, trazas)
    return render(request, "reportes/trazabilidad.html", {"q": q, "pedido": pedido, "trazas": trazas})


def _traza_pdf(q, pedido, trazas):
    secciones = []
    if pedido:
        secciones.append({"titulo": f"Pedido {pedido.codigo}", "texto":
                          f"Cliente {pedido.cliente.codigo} · confirmado {pedido.fecha_confirmacion:%d/%m/%Y} · comprometido "
                          f"{pedido.fecha_comprometida:%d/%m/%Y}" if pedido.fecha_comprometida else f"Cliente {pedido.cliente.codigo}",
                          "encabezado": ["Producto", "Longitud", "Piezas", "Despachadas"],
                          "filas": [[l.producto.codigo, l.longitud_m, l.cantidad, l.piezas_despachadas] for l in pedido.lineas.all()]})
    for t in trazas:
        c = t["corrida"]
        secciones.append({"titulo": f"Corrida {c.codigo} — {c.pista} — {c.producto.codigo} — {c.fecha:%d/%m/%Y}",
                          "encabezado": ["Insumo", "Lote", "Proveedor", "Cantidad"],
                          "filas": [[m.insumo.nombre, m.lote.codigo if m.lote else "", m.lote.proveedor.nombre if m.lote and m.lote.proveedor else "",
                                     -m.cantidad] for m in t["lotes"]]})
        secciones.append({"encabezado": ["Ensayo", "Fecha", "MPa", "Conforme"],
                          "filas": [[e.get_edad_display(), f"{e.fecha:%d/%m/%Y}", e.resistencia_mpa,
                                     {True: "Sí", False: "No", None: "—"}[e.conforme]] for e in t["ensayos"]]})
    return gen.pdf(f"trazabilidad_{q}", "Trazabilidad corrida – lote – ensayo", secciones, f"Consulta: {q}")


@R.rol_requerido(R.REPORTE_PROGRAMA)
def ir_pdf_programa(request, pk):
    prog = get_object_or_404(ProgramaProduccion, pk=pk)
    return redirect(f"/reportes/programa.pdf?desde={prog.fecha_inicio:%Y-%m-%d}&hasta={(prog.fecha_fin or prog.fecha_inicio):%Y-%m-%d}")
