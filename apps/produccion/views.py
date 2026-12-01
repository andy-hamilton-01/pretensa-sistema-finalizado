import re
from collections import defaultdict
from datetime import timedelta
from statistics import mean, pstdev

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.catalogo.models import Pista, Producto, def_entero, def_fecha, entero_no_negativo, param
from apps.cuentas import roles as R
from apps.inventario import servicios as inv
from apps.inventario.servicios import SaldoInsuficiente
from apps.optimizacion import corte

from . import servicios
from .forms import CierreCorridaForm, CorteForm, EnsayoForm, EventoCambioForm, GenerarProgramaForm
from .models import Corrida, Ensayo, EventoCambio, ProgramaProduccion

EJEMPLO_P96 = "4,50 x 2\n4,33 x 26\n4,25 x 12\n4,01 x 13\n3,93 x 7\n3,46 x 2\n2,90 x 1"


# ---------------------------------------------------------------------------
# Programas
# ---------------------------------------------------------------------------

@R.rol_requerido(R.VER_PROGRAMA)
def programas(request):
    form = GenerarProgramaForm(request.POST or None, initial={"desde": timezone.localdate() + timedelta(days=1)})
    puede = R.tiene_rol(request.user, R.EDITAR_PROGRAMA)
    if request.method == "POST" and puede and form.is_valid():
        try:
            propuesta = servicios.generar_propuesta(form.cleaned_data["desde"], form.cleaned_data["reponer_stock"],
                                                    relleno=form.cleaned_data["relleno"],
                                                    regla_corte=not form.cleaned_data["relleno"])
        except ValueError as exc:
            messages.error(request, str(exc))
            propuesta = None
        if propuesta is None:
            messages.info(request, "No hay demanda pendiente de programar.")
        else:
            request.session["propuesta"] = propuesta
            return redirect("produccion:propuesta")
    return render(request, "produccion/programas.html", {
        "programas": ProgramaProduccion.objects.select_related("creado_por", "aprobado_por")[:50],
        "form": form, "puede_generar": puede, "pendientes": servicios.demanda_pendiente(),
    })


@R.rol_requerido(R.EDITAR_PROGRAMA)
def propuesta(request):
    datos = request.session.get("propuesta")
    if not datos:
        messages.info(request, "Genere primero una propuesta.")
        return redirect("produccion:programas")
    if request.method == "POST":
        regla = request.POST.get("regla", "quincenal")
        if regla not in datos["reglas"]:
            regla = "quincenal"
        programa = servicios.guardar_programa(datos, regla, request.user, request.POST.get("nombre") or None)
        del request.session["propuesta"]
        messages.success(request, f"Programa «{programa.nombre}» guardado como borrador con {programa.corridas.count()} corridas.")
        return redirect("produccion:programa", pk=programa.pk)
    def fecha(texto):
        return timezone.datetime.fromisoformat(texto).date()

    corridas = {c["idx"]: {**c, "compromiso_fecha": fecha(c["compromiso"])} for c in datos["corridas"]}
    tablas = {}
    for regla, info in datos["reglas"].items():
        filas = []
        for a in sorted(info["asignaciones"], key=lambda a: (a["fecha"], a["pista"])):
            filas.append({**a, "fecha_d": fecha(a["fecha"]), "corrida": corridas[a["idx"]]})
        tablas[regla] = filas
    edd, agr = datos["reglas"]["edd"]["resumen"], datos["reglas"]["agrupado"]["resumen"]
    quin = datos["reglas"].get("quincenal", {}).get("resumen", agr)
    balance = {
        "cambios_evitados": (edd["cambios_maquina"] + edd["cambios_molde"]) - (quin["cambios_maquina"] + quin["cambios_molde"]),
        "horas_ahorradas": edd["horas_preparacion"] - quin["horas_preparacion"],
        "atraso_adicional": quin["atraso_total_dias"] - edd["atraso_total_dias"],
    }
    return render(request, "produccion/propuesta.html", {
        "datos": datos, "desde": fecha(datos["desde"]), "tablas": tablas, "edd": edd, "agr": agr, "quin": quin,
        "balance": balance, "hasta": fecha(datos["hasta"]) if datos.get("hasta") else None,
        "excepciones": [{**e, "corrida": corridas[e["idx"]]} for e in datos.get("excepciones", [])],
        "ajustadas": [c for c in corridas.values() if c.get("regla") and c["regla"].get("recuperado")],
        "bajas": sum(1 for c in corridas.values() if c.get("baja_ocupacion")), "ocupacion_minima": param("ocupacion-minima-pct"),
    })


@R.rol_requerido(R.VER_PROGRAMA)
def programa(request, pk):
    prog = get_object_or_404(ProgramaProduccion, pk=pk)
    if request.method == "POST" and "aprobar" in request.POST and R.tiene_rol(request.user, R.EDITAR_PROGRAMA):
        try:
            servicios.aprobar_programa(prog, request.user)
            messages.success(request, "Programa aprobado: los encargados de pista ya lo ven en el programa del día, "
                                      "con el aviso de cada cambio un día antes.")
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect("produccion:programa", pk=pk)
    por_dia = defaultdict(list)
    for c in prog.corridas.select_related("pista", "producto").prefetch_related("piezas__linea_pedido__pedido"):
        por_dia[c.fecha].append(c)
    return render(request, "produccion/programa.html", {
        "programa": prog, "por_dia": sorted(por_dia.items()), "puede_aprobar": R.tiene_rol(request.user, R.EDITAR_PROGRAMA),
        "excepciones": prog.excepciones.select_related("corrida", "registrado_por"),
    })


@R.rol_requerido(R.VER_PROGRAMA)
def programa_dia(request):
    fecha = def_fecha(request.GET.get("fecha"), timezone.localdate())  # BUG-12: fecha mal escrita → hoy
    corridas = Corrida.objects.filter(fecha=fecha).exclude(estado=Corrida.ANULADA) \
        .select_related("pista", "producto", "programa").prefetch_related("piezas__linea_pedido__pedido")
    return render(request, "produccion/programa_dia.html", {
        "fecha": fecha, "corridas": corridas, "anterior": fecha - timedelta(days=1), "siguiente": fecha + timedelta(days=1),
        "cambios_hoy": servicios.cambios_previstos(fecha), "cambios_manana": servicios.cambios_previstos(fecha + timedelta(days=1)),
        "es_pista": R.tiene_rol(request.user, R.REGISTRAR_PISTA), "es_lab": R.tiene_rol(request.user, R.CERRAR_CORRIDA),
    })


# ---------------------------------------------------------------------------
# Corridas
# ---------------------------------------------------------------------------

@R.rol_requerido(R.VER_CORRIDAS)
def corridas(request):
    qs = Corrida.objects.select_related("pista", "producto")
    f = request.GET
    if f.get("estado"):
        qs = qs.filter(estado=f["estado"])
    if f.get("pista"):
        qs = qs.filter(pista__numero=f["pista"])
    if f.get("producto"):
        qs = qs.filter(producto_id=f["producto"])
    if f.get("desde"):
        qs = qs.filter(fecha__gte=f["desde"])
    if f.get("hasta"):
        qs = qs.filter(fecha__lte=f["hasta"])
    if f.get("q"):
        qs = qs.filter(Q(codigo__icontains=f["q"]) | Q(observacion__icontains=f["q"]))
    pagina = Paginator(qs, 40).get_page(f.get("page"))
    consulta = f.copy()
    consulta.pop("page", None)
    return render(request, "produccion/corridas.html", {
        "pagina": pagina, "estados": Corrida.ESTADOS, "pistas": Pista.objects.all(), "productos": Producto.objects.all(),
        "f": f, "consulta": consulta.urlencode(),
    })


@R.rol_requerido(R.VER_CORRIDAS)
def corrida(request, pk):
    c = get_object_or_404(Corrida.objects.select_related("pista", "producto__familia", "programa"), pk=pk)
    accion = request.POST.get("accion")
    if request.method == "POST":
        if accion == "iniciar" and R.tiene_rol(request.user, R.REGISTRAR_PISTA):
            try:
                servicios.iniciar_corrida(c, request.user)
                messages.success(request, "Vaciado iniciado.")
            except ValueError as exc:
                messages.error(request, str(exc))
        elif accion == "fin_vaciado" and R.tiene_rol(request.user, R.REGISTRAR_PISTA) and c.estado == Corrida.EN_PROCESO:
            c.fin_vaciado = timezone.now()
            c.save(update_fields=["fin_vaciado"])
            messages.success(request, "Fin del vaciado registrado.")
        elif accion == "ensayo" and R.tiene_rol(request.user, R.REGISTRAR_ENSAYO):
            ef = EnsayoForm(request.POST, corrida=c)
            if ef.is_valid():
                e = ef.save(commit=False)
                e.corrida, e.registrado_por = c, request.user
                e.save()
                for pedido in c.pedidos:
                    pedido.actualizar_estado(usuario=request.user)
                estado = {True: "conforme", False: "BAJO EL MÍNIMO DE LA NORMA", None: "registrado"}[e.conforme]
                messages.success(request, f"Ensayo {e.get_edad_display()} de {e.resistencia_mpa} MPa: {estado}.")
            else:
                errores = "; ".join(e for lista in ef.errors.values() for e in lista)
                messages.error(request, f"Revise los datos del ensayo: {errores}")
        return redirect("produccion:corrida", pk=pk)
    consumo_teorico, m3 = servicios.consumo_de_corrida(c)
    return render(request, "produccion/corrida.html", {
        "c": c, "piezas": c.piezas.select_related("linea_pedido__pedido"), "ensayos": c.ensayos.all(),
        "consumos": c.consumos.select_related("insumo", "lote"), "cambios": c.cambios.all(),
        "consumo_teorico": consumo_teorico.items(), "m3": m3,
        "ensayo_form": EnsayoForm(initial={"fecha": timezone.localdate()}),
        "es_pista": R.tiene_rol(request.user, R.REGISTRAR_PISTA), "es_lab": R.tiene_rol(request.user, R.CERRAR_CORRIDA),
        "es_ensayista": R.tiene_rol(request.user, R.REGISTRAR_ENSAYO),
    })


@R.rol_requerido(R.CERRAR_CORRIDA)
def cerrar(request, pk):
    c = get_object_or_404(Corrida.objects.select_related("pista", "producto__familia"), pk=pk)
    if c.estado in (Corrida.CERRADA, Corrida.ANULADA):
        messages.info(request, "La corrida ya está cerrada.")
        return redirect("produccion:corrida", pk=pk)
    piezas = list(c.piezas.select_related("linea_pedido__pedido"))
    form = CierreCorridaForm(request.POST or None, initial={"remanente_por_hilera": c.remanente_esperado_m, "ubicacion": "F1"})
    if request.method == "POST" and form.is_valid():
        try:
            cantidades = {p.pk: entero_no_negativo(request.POST.get(f"p_{p.pk}", p.cantidad_plan),
                                                   f"Las piezas cortadas de {p.longitud_m} m") for p in piezas}
            servicios.cerrar_corrida(c, cantidades, form.cleaned_data["remanente_por_hilera"], request.user,
                                     form.cleaned_data["ubicacion"], form.cleaned_data["ml_observados"],
                                     form.cleaned_data.get("resistencia_transferencia"))
            messages.success(request, "Corrida cerrada: se descontó la materia prima y se ingresó el producto al patio.")
            return redirect("produccion:corrida", pk=pk)
        except (ValueError, SaldoInsuficiente) as exc:
            messages.error(request, str(exc))
    consumo, m3 = servicios.consumo_de_corrida(c)
    return render(request, "produccion/cerrar.html", {"c": c, "piezas": piezas, "form": form, "consumo": consumo.items(), "m3": m3})


# ---------------------------------------------------------------------------
# Optimizador de corte
# ---------------------------------------------------------------------------

@R.rol_requerido(R.USAR_CORTE)
def corte_view(request):
    inicial = {}
    if request.GET.get("ejemplo") == "p96":
        inicial = {"producto": Producto.objects.filter(codigo="LH 16/60").first(), "pista": Pista.objects.filter(numero=1).first(),
                   "demanda": EJEMPLO_P96}
    form = CorteForm(request.POST or None, initial=inicial)
    resultado = heuristica = None
    if request.method == "POST" and form.is_valid():
        producto = form.cleaned_data["producto"]
        hileras = form.cleaned_data["hileras"] or producto.hileras
        demandas = [corte.Demanda(l, n) for l, n in form.cleaned_data["demanda"]]
        try:
            resultado, heuristica = corte.comparar(
                demandas, float(form.cleaned_data["pista"].longitud_m), hileras, float(producto.familia.minimo_tecnico_m),
                ancho_corte_m=float(param("ancho-corte-m")), muestra_m=float(param("muestra-laboratorio-m")),
                relleno_m=form.cleaned_data["relleno"] or None,
            )
        except ValueError as exc:
            messages.error(request, str(exc))
    costo = float(param("costo-ml-vigueta-bs"))
    return render(request, "produccion/corte.html", {
        "form": form, "r": resultado, "h": heuristica, "hay_pulp": corte.HAY_PULP,
        "ahorro_m": round(heuristica.remanente_total_m - resultado.remanente_total_m, 2) if resultado else None,
        "costo_ml": costo,
    })


# ---------------------------------------------------------------------------
# Cambios de máquina y de molde
# ---------------------------------------------------------------------------

@R.rol_requerido(R.VER_CORRIDAS)
def cambios(request):
    from .forms import MuestreoCuadrillaForm
    from .models import MuestreoCuadrilla

    anios = sorted({d.year for d in Corrida.objects.dates("fecha", "year")}, reverse=True)
    anio = def_entero(request.GET.get("anio"), anios[0] if anios else timezone.localdate().year)  # BUG-04
    ventana = def_entero(request.GET.get("ventana"), 30)
    if ventana not in (7, 14, 30):
        ventana = 30
    form = EventoCambioForm(request.POST if "cambio" in request.POST else None)
    muestreo = MuestreoCuadrillaForm(request.POST if "muestreo" in request.POST else None,
                                     initial={"fecha": timezone.localdate()})
    puede = R.tiene_rol(request.user, R.REGISTRAR_PISTA)
    puede_muestreo = R.tiene_rol(request.user, R.EDITAR_PROGRAMA)
    if request.method == "POST":
        if "cambio" in request.POST and puede and form.is_valid():
            ev = form.save(commit=False)
            ev.registrado_por = request.user
            ev.corrida = Corrida.objects.filter(pista=ev.pista, fecha=timezone.localtime(ev.fin).date()).first()
            ev.save()
            messages.success(request, f"Cambio registrado: {ev.duracion_min} min "
                                      f"(meta {EventoCambio.META_MIN.get(ev.tipo_cambio, 0):.1f} min).")
            return redirect(f"{request.path}?anio={anio}")
        if "muestreo" in request.POST and puede_muestreo and muestreo.is_valid():
            m = muestreo.save(commit=False)
            m.registrado_por = request.user
            m.save()
            messages.success(request, f"Muestreo registrado: ocupación {m.ocupacion:.1f} %.")
            return redirect(f"{request.path}?anio={anio}")
    eventos = EventoCambio.objects.select_related("pista", "registrado_por")
    estadistica = []
    for tipo, nombre in EventoCambio.TIPOS_CAMBIO:
        duraciones = [e.duracion_min for e in eventos if e.tipo_cambio == tipo]
        if duraciones:
            estadistica.append({"tipo": nombre, "n": len(duraciones), "media": round(mean(duraciones), 1),
                                "desv": round(pstdev(duraciones), 1) if len(duraciones) > 1 else 0,
                                "meta": EventoCambio.META_MIN[tipo]})
    maquina = [e.duracion_min for e in eventos if e.tipo == EventoCambio.MAQUINA]
    return render(request, "produccion/cambios.html", {
        "analisis": servicios.analisis_cambios(anio, ventana), "anio": anio, "anios": anios, "form": form,
        "puede_registrar": puede, "ventana": ventana, "ventanas": servicios.comparar_ventanas(anio),
        "eventos": eventos[:30], "estadistica": estadistica, "media_maquina": round(mean(maquina), 1) if maquina else None,
        "muestreo_form": muestreo, "puede_muestreo": puede_muestreo, "muestreos": MuestreoCuadrilla.objects.all()[:8],
        "h_maquina": param("cambio-maquina-h"), "h_molde": param("cambio-molde-h"),
    })


@R.rol_requerido(R.VER_CORRIDAS)
def ensayos(request):
    qs = Ensayo.objects.select_related("corrida__producto__familia", "corrida__pista")
    filas = list(qs[:200])
    evaluados = [e for e in qs if e.conforme is not None]
    bajo = sum(1 for e in evaluados if not e.conforme)
    return render(request, "produccion/ensayos.html", {
        "ensayos": filas, "evaluados": len(evaluados), "bajo": bajo,
        "pct_bajo": round(100 * bajo / len(evaluados), 1) if evaluados else None,
        "norma24": param("norma-vp-24h-mpa"), "norma28": param("norma-vp-28d-mpa"),
    })


# ---------------------------------------------------------------------------
# Plan maestro: pronóstico, programa maestro y requerimiento de materiales
# ---------------------------------------------------------------------------

@R.rol_requerido(R.VER_PLAN_MAESTRO)
def maestro(request):
    from datetime import timedelta as _td

    from apps.catalogo.models import CapacidadPlanta

    from . import planificacion as plan
    from .forms import CapacidadForm, VentaMensualForm
    from .models import VentaMensual

    editor = R.tiene_rol(request.user, R.EDITAR_PROGRAMA)
    hoy = timezone.localdate()
    venta_form = VentaMensualForm(request.POST if "venta" in request.POST else None,
                                  initial={"anio": hoy.year, "mes": hoy.month})
    cap_form = CapacidadForm(request.POST if "capacidad" in request.POST else None,
                             initial={"vigente_desde": hoy, "corridas_dia_viguetera": 3, "corridas_dia_extrusora": 3})
    if request.method == "POST" and editor:
        if "venta" in request.POST and venta_form.is_valid():
            d = venta_form.cleaned_data
            ml = d["ml"]
            origen = VentaMensual.MANUAL
            if ml is None:
                ml, origen = plan.venta_del_mes_desde_despachos(d["anio"], d["mes"]), VentaMensual.SISTEMA
            VentaMensual.objects.update_or_create(anio=d["anio"], mes=d["mes"], defaults={
                "ml": ml, "origen": origen, "registrado_por": request.user})
            messages.success(request, f"Venta de {plan.nombre_mes(d['anio'], d['mes'])}: {ml:,.0f} ml registrada.")
            return redirect("produccion:maestro")
        if "capacidad" in request.POST and cap_form.is_valid():
            d = cap_form.cleaned_data
            CapacidadPlanta.objects.filter(vigente_hasta__isnull=True, vigente_desde__lt=d["vigente_desde"]) \
                .update(vigente_hasta=d["vigente_desde"] - _td(days=1))
            CapacidadPlanta.objects.filter(vigente_desde=d["vigente_desde"]).delete()
            CapacidadPlanta.objects.create(**d)
            messages.success(request, "Capacidad registrada: rige desde " + f"{d['vigente_desde']:%d/%m/%Y}.")
            return redirect("produccion:maestro")
        if venta_form.errors or cap_form.errors:
            messages.error(request, "Revise los datos: " + "; ".join(
                e for f in (venta_form, cap_form) for l in f.errors.values() for e in l))
    desde_txt = request.GET.get("desde", "")
    try:
        desde = tuple(int(x) for x in desde_txt.split("-")) if desde_txt else None
        if desde and (len(desde) != 2 or not 1 <= desde[1] <= 12):
            raise ValueError
    except ValueError:
        desde = None
        messages.warning(request, "El mes de inicio no es válido (use AAAA-MM); se muestra el horizonte por defecto.")
    escenario = def_entero(request.GET.get("planta"), None)
    if escenario is not None and not 1 <= escenario <= 20:
        escenario = None
    try:
        pm = plan.programa_maestro(desde, cap_planta=escenario, constituir_ss=bool(request.GET.get("constituir")))
        seg = plan.seguimiento(pm["modelo"])
    except ValueError as exc:
        messages.error(request, str(exc))
        return render(request, "produccion/maestro.html", {"error": True, "venta_form": venta_form, "editor": editor})
    mod = pm["modelo"]
    pron_tabla = [{"nombre": plan.nombre_mes(a, m), "venta_base": mod["ventas"][m - 1], "indice": mod["indices"][m - 1],
                   "suavizado": mod["suavizados"][m - 1], "pronostico": mod["pronostico"][m - 1]}
                  for a, m in [(f["anio"], f["mes"]) for f in pm["filas"]]]
    grafico = {"etiquetas": [plan.nombre_mes(mod["anio_base"], m)[:3] + f" {str(mod['anio_base'])[2:]}" for m in range(1, 13)]
               + [f["nombre"][:3] + f" {str(f['anio'])[2:]}" for f in pm["filas"]],
               "ventas": mod["ventas"] + [None] * len(pm["filas"]),
               "pronostico": [None] * 12 + [f["pronostico"] for f in pm["filas"]],
               "real": [None] * 12 + [next((s["real"] for s in seg["filas"] if (s["anio"], s["mes"]) == (f["anio"], f["mes"])), None)
                                      for f in pm["filas"]]}
    return render(request, "produccion/maestro.html", {
        "pm": pm, "mod": mod, "seg": seg, "pron_tabla": pron_tabla, "grafico": grafico, "editor": editor,
        "venta_form": venta_form, "cap_form": cap_form, "capacidades": CapacidadPlanta.objects.all()[:10],
        "premoldeados": plan.requerimiento_premoldeados(), "escenario": escenario, "desde": desde_txt,
        "constituir": bool(request.GET.get("constituir")), "stock_ml": plan.stock_vigueta_ml(),
        "ss_ml": param("ss-vigueta-ml"), "ventas": VentaMensual.objects.filter(anio__gt=mod["anio_base"]),
        "ml_corrida": param("ml-por-corrida-vigueta"), "m3_corrida": param("m3-por-corrida-vigueta"),
    })


@R.rol_requerido(R.USAR_CORTE)
def regla(request):
    """Regla de combinación de longitudes (apartado 5.2.1.3): ajuste de un patrón y simulación sobre el registro."""
    from apps.optimizacion import regla_corte

    from .forms import ReglaCorteForm

    inicial = {}
    if request.GET.get("ejemplo") == "130":
        inicial = {"producto": Producto.objects.filter(codigo="VP4").first(), "pista": Pista.objects.filter(numero=4).first(),
                   "patron": "5,30 x 6\n5,20 x 12\n5,10 x 12\n4,80 x 1\n2,70 x 1"}
    form = ReglaCorteForm(request.POST or None, initial=inicial)
    resultado = filas = None
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        producto, pista = d["producto"], d["pista"]
        largo = float(pista.longitud_m)
        if d["remanente"] is not None:
            largo = sum(l * n for l, n in d["patron"].items()) + float(d["remanente"])
        if producto.familia.es_vigueta:
            resultado = regla_corte.ajuste_por_regla(d["patron"], largo, producto.familia.minimo_tecnico_m, producto.hileras,
                                                     True, servicios.alta_rotacion(), servicios.cupos_regla(),
                                                     ancho_corte_m=float(param("ancho-corte-regla-m")))
        else:
            estandar = [float(i["longitud"]) for i in inv.resumen_pt() if i["producto"] == producto and i["alerta"]]
            resultado = regla_corte.ajuste_por_regla(d["patron"], largo, producto.familia.minimo_tecnico_m, producto.hileras,
                                                     False, estandar=estandar,
                                                     ancho_corte_m=float(param("ancho-corte-regla-m")))
        longitudes = sorted(set(resultado.filas_antes) | set(resultado.filas_despues), reverse=True)
        filas = [{"longitud": l / 1000, "antes": resultado.filas_antes.get(l, 0), "despues": resultado.filas_despues.get(l, 0),
                  "m_antes": l * resultado.filas_antes.get(l, 0) / 1000, "m_despues": l * resultado.filas_despues.get(l, 0) / 1000}
                 for l in longitudes]
        if resultado.sobrante_antes_mm < 0:
            messages.error(request, "Las piezas superan la longitud útil de la pista: revise el patrón.")
    anios = sorted({d.year for d in Corrida.objects.filter(estado=Corrida.CERRADA).dates("fecha", "year")}, reverse=True)
    anio = def_entero(request.GET.get("anio"), anios[-1] if anios else timezone.localdate().year)
    muestra_txt = request.GET.get("muestra", "").strip()
    muestra = [m for m in re.split(r"[\s,;]+", muestra_txt) if m] or None
    if muestra:
        muestra = [m if m.upper().startswith("H25-") else f"H25-{m}" for m in muestra]
    simulacion = servicios.simular_regla(anio, muestra) if anios else None
    return render(request, "produccion/regla.html", {
        "form": form, "r": resultado, "filas": filas, "simulacion": simulacion, "anio": anio, "anios": anios,
        "muestra": muestra_txt, "n_muestra": len(muestra) if muestra else None,
        "alta": servicios.alta_rotacion(), "tope": param("tope-ajuste-longitud-pct"),
        "umbral": param("unidades-alta-rotacion"), "kerf": param("ancho-corte-regla-m"),
    })
