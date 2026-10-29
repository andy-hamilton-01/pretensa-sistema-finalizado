"""Indicadores del tablero (sección 6.4 del brief)."""
from collections import defaultdict
from decimal import Decimal

from django.db.models import Count, Sum

from apps.catalogo.models import Familia, Insumo, param
from apps.inventario import servicios as inv
from apps.pedidos import servicios as ped
from apps.pedidos.models import Pedido
from apps.produccion import servicios as prod
from apps.produccion.models import Corrida, Ensayo

MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]


def remanente(anio):
    """Remanente por familia y por mes: metros, % de lo producido y fracción evitable."""
    qs = Corrida.objects.filter(estado=Corrida.CERRADA, fecha__year=anio).select_related("producto__familia")
    por_familia = defaultdict(lambda: {"ml": Decimal(0), "rem": Decimal(0), "evit": Decimal(0), "registros": 0})
    por_mes = defaultdict(lambda: {"ml": Decimal(0), "rem": Decimal(0), "evit": Decimal(0)})
    for c in qs:
        fam = c.producto.familia
        evit = c.remanente_evitable_m
        for d in (por_familia[fam.codigo], por_mes[c.fecha.month]):
            d["ml"] += c.ml_efectivos
            d["rem"] += c.remanente_total_m
            d["evit"] += evit
        por_familia[fam.codigo]["registros"] += 1
    nombres = {f.codigo: f for f in Familia.objects.all()}
    filas = []
    for cod, d in sorted(por_familia.items(), key=lambda x: -x[1]["rem"]):
        total = d["ml"] + d["rem"]
        filas.append({"familia": nombres.get(cod), "codigo": cod, "registros": d["registros"], "ml": d["ml"], "rem": d["rem"],
                      "pct": 100 * d["rem"] / total if total else 0, "evit": d["evit"],
                      "pct_evit": 100 * d["evit"] / d["rem"] if d["rem"] else 0,
                      "minimo": nombres[cod].minimo_tecnico_m if cod in nombres else None})
    ml = sum((f["ml"] for f in filas), Decimal(0))
    rem = sum((f["rem"] for f in filas), Decimal(0))
    evit = sum((f["evit"] for f in filas), Decimal(0))
    meses = [{"mes": MESES[m - 1], "ml": float(por_mes[m]["ml"]), "rem": float(por_mes[m]["rem"]),
              "pct": float(100 * por_mes[m]["rem"] / (por_mes[m]["ml"] + por_mes[m]["rem"])) if por_mes[m]["ml"] else 0,
              "evit": float(por_mes[m]["evit"])} for m in range(1, 13)]
    return {"filas": filas, "ml": ml, "rem": rem, "evit": evit, "pct": 100 * rem / (ml + rem) if ml else 0,
            "registros": qs.count(), "corridas": qs.exclude(grupo_combinado="").values("grupo_combinado").distinct().count()
            + qs.filter(grupo_combinado="").count(), "meses": meses}


def corridas_mensuales(anio):
    datos = defaultdict(lambda: [0] * 12)
    for fila in Corrida.objects.filter(fecha__year=anio).exclude(estado=Corrida.ANULADA) \
            .values("fecha__month", "producto__familia__es_vigueta").annotate(n=Count("id")):
        clave = "Viguetas" if fila["producto__familia__es_vigueta"] else "Premoldeados"
        datos[clave][fila["fecha__month"] - 1] = fila["n"]
    return dict(datos)


def calidad(anio):
    qs = Ensayo.objects.filter(fecha__year=anio).select_related("corrida__producto__familia")
    por_edad = defaultdict(lambda: {"n": 0, "bajo": 0, "suma": Decimal(0)})
    for e in qs:
        if e.conforme is None:
            continue
        d = por_edad[e.get_edad_display()]
        d["n"] += 1
        d["suma"] += e.resistencia_mpa
        d["bajo"] += 0 if e.conforme else 1
    return [{"edad": k, "n": v["n"], "media": v["suma"] / v["n"], "bajo": v["bajo"], "pct": 100 * v["bajo"] / v["n"],
             "minimo": param("norma-vp-24h-mpa") if k == "24 horas" else param("norma-vp-28d-mpa")}
            for k, v in por_edad.items() if v["n"]]


def existencias():
    insumos = []
    for ins in Insumo.objects.all():
        d = inv.punto_reorden_insumo(ins)
        insumos.append({"insumo": ins, **d})
    pt = inv.resumen_pt()
    return {"insumos": insumos, "alertas_mp": sum(1 for i in insumos if i["alerta"]),
            "pt_alertas": [p for p in pt if p["alerta"]], "pt_piezas": sum(p["saldo"] for p in pt)}


def tablero(anio):
    rem = remanente(anio)
    cam = prod.analisis_cambios(anio)
    costo_ml = param("costo-ml-vigueta-bs")
    costo_h = param("costo-hora-mo-bs") * param("operarios-cambio", 3)
    valor = {
        "remanente": rem["rem"] * costo_ml,
        "remanente_evitable": rem["evit"] * costo_ml,
        "cambios_evitables": Decimal(str(cam["horas_evitables"])) * costo_h,
        "costo_ml": costo_ml, "costo_h_cuadrilla": costo_h,
    }
    valor["total_evitable"] = valor["remanente_evitable"] + valor["cambios_evitables"]
    pedidos_anio = Pedido.objects.filter(fecha_confirmacion__year=anio)
    return {
        "anio": anio, "rem": rem, "cambios": cam, "pedidos": ped.indicadores_cumplimiento(pedidos_anio),
        "pedidos_total": pedidos_anio.count(), "existencias": existencias(), "calidad": calidad(anio), "valor": valor,
        "mensual": corridas_mensuales(anio),
        "ml_total": Corrida.objects.filter(estado=Corrida.CERRADA, fecha__year=anio).aggregate(t=Sum("ml_efectivos"))["t"] or 0,
    }
