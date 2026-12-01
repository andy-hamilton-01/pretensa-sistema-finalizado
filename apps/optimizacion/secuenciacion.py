"""
Programación y secuenciación de corridas con verificación de capacidad.

Recursos
--------
- 7 pistas; cada corrida ocupa su pista un ciclo de ~24 h (vaciado, curado,
  destensado y corte), así que una pista admite una corrida por día.
- 1 viguetera (VP, pistas 1 a 6) y 1 extrusora (LH, PM, LAM, COR). Cada
  máquina vacía como máximo ``corridas_max_dia`` corridas por día (máximo
  observado en 2025: viguetera 3, extrusora 2).

Tiempos de preparación
----------------------
- Cambio de máquina en una pista (viguetera ↔ extrusora): 1,5 h.
- Cambio de molde de la extrusora (otro espesor u otro producto): 0,5 h.

Reglas comparadas (método dialéctico: agrupar frente a cumplir plazos)
----------------------------------------------------------------------
- EDD (Earliest Due Date): por fecha comprometida, sin más criterio.
- EDD con agrupamiento: parte del orden EDD y, cuando la máquina acaba de
  trabajar con un molde, adelanta otra corrida del MISMO molde solo si con ello
  no aumenta el número de corridas atrasadas ni el atraso total (holgura).

El simulador asigna cada corrida, en el orden de la secuencia, al primer día
con máquina disponible y a la pista libre que no obligue a cambiar de máquina
(si la hay), respetando las pistas permitidas de la familia.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta


@dataclass
class Trabajo:
    """Una corrida por programar."""

    id: object
    maquina: str  # "viguetera" | "extrusora"
    molde: str
    fecha_compromiso: object  # date
    pistas: list  # pistas permitidas en orden de preferencia
    etiqueta: str = ""
    dias_ciclo: int = 1  # días hasta que el producto está disponible


@dataclass
class Estado:
    """Situación de la planta antes de programar."""

    ultima_maquina_pista: dict = field(default_factory=dict)  # pista -> máquina
    ultimo_molde: str | None = None  # último molde montado en la extrusora
    ocupadas: set = field(default_factory=set)  # {(pista, fecha)}
    uso_maquina: dict = field(default_factory=dict)  # {(maquina, fecha): corridas}
    capacidad: dict = field(default_factory=lambda: {"viguetera": 3, "extrusora": 2})


@dataclass
class Asignacion:
    trabajo: Trabajo
    fecha: object
    pista: int
    cambio_maquina: bool
    cambio_molde: bool

    @property
    def fecha_disponible(self):
        return self.fecha + timedelta(days=self.trabajo.dias_ciclo)

    @property
    def atraso_dias(self):
        return max(0, (self.fecha_disponible - self.trabajo.fecha_compromiso).days)


def simular(secuencia, estado, desde, horas_maquina=1.5, horas_molde=0.5, horizonte=120):
    """Asigna día y pista a cada trabajo respetando la capacidad."""
    ocupadas = set(estado.ocupadas)
    uso = defaultdict(int, estado.uso_maquina)
    ultima = dict(estado.ultima_maquina_pista)
    molde = estado.ultimo_molde
    ultimo_dia = {}  # la secuencia de cada máquina no retrocede en el tiempo
    asignaciones = []
    for t in secuencia:
        dia = max(desde, ultimo_dia.get(t.maquina, desde))
        elegido = None
        for _ in range(horizonte):
            if uso[(t.maquina, dia)] < estado.capacidad.get(t.maquina, 1):
                libres = [p for p in t.pistas if (p, dia) not in ocupadas]
                if libres:
                    sin_cambio = [p for p in libres if ultima.get(p) in (None, t.maquina)]
                    elegido = (sin_cambio or libres)[0]
                    break
            dia += timedelta(days=1)
        if elegido is None:
            raise ValueError(f"No hay capacidad para {t.etiqueta or t.id} en {horizonte} días.")
        cm = ultima.get(elegido) not in (None, t.maquina)
        cmo = t.maquina == "extrusora" and molde is not None and molde != t.molde
        asignaciones.append(Asignacion(t, dia, elegido, cm, cmo))
        ocupadas.add((elegido, dia))
        uso[(t.maquina, dia)] += 1
        ultima[elegido] = t.maquina
        if t.maquina == "extrusora":
            molde = t.molde
        ultimo_dia[t.maquina] = dia
    return asignaciones, resumen(asignaciones, horas_maquina, horas_molde)


def resumen(asignaciones, horas_maquina=1.5, horas_molde=0.5):
    cm = sum(a.cambio_maquina for a in asignaciones)
    cmo = sum(a.cambio_molde for a in asignaciones)
    atrasos = [a.atraso_dias for a in asignaciones]
    return {
        "corridas": len(asignaciones),
        "cambios_maquina": cm,
        "cambios_molde": cmo,
        "horas_preparacion": cm * horas_maquina + cmo * horas_molde,
        "atrasadas": sum(1 for x in atrasos if x > 0),
        "atraso_total_dias": sum(atrasos),
        "atraso_max_dias": max(atrasos, default=0),
    }


def orden_edd(trabajos):
    return sorted(trabajos, key=lambda t: (t.fecha_compromiso, t.maquina, t.molde, str(t.id)))


def orden_agrupado(trabajos, estado, desde, **kw):
    """EDD con agrupamiento por molde mientras la holgura lo permita."""
    pendientes = orden_edd(trabajos)
    secuencia = []
    ultimo = {"extrusora": estado.ultimo_molde, "viguetera": "VP"}
    while pendientes:
        cabeza = pendientes[0]
        elegido = cabeza
        # Candidato: siguiente trabajo con el mismo molde que tiene montado la extrusora
        if cabeza.maquina == "extrusora" or any(p.maquina == "extrusora" for p in pendientes):
            mismo = [p for p in pendientes if p.maquina == "extrusora" and p.molde == ultimo["extrusora"]]
            if mismo and mismo[0] is not cabeza and cabeza.molde != ultimo["extrusora"]:
                base = simular(secuencia + pendientes, estado, desde, **kw)[1]
                resto = [p for p in pendientes if p is not mismo[0]]
                alt = simular(secuencia + [mismo[0]] + resto, estado, desde, **kw)[1]
                if alt["atrasadas"] <= base["atrasadas"] and alt["atraso_total_dias"] <= base["atraso_total_dias"]:
                    elegido = mismo[0]
        secuencia.append(elegido)
        pendientes.remove(elegido)
        ultimo[elegido.maquina] = elegido.molde
    return secuencia


def _grupo(t):
    return (t.maquina, t.molde if t.maquina == "extrusora" else "VP")


def orden_quincenal(trabajos, estado, desde, siguiente_grupo=None, **kw):
    """Regla de secuenciación del Capítulo V (apartado 5.2.1.2 a), pasos 3 a 5.

    3. Agrupa las corridas por máquina y, en la extrusora, por molde.
    4. Ordena los grupos por la fecha comprometida más temprana de sus pedidos; el grupo que inicia la
       quincena siguiente (``siguiente_grupo``) va al final cuando no aumenta los atrasos. Un grupo igual
       al molde montado en la extrusora va primero si tampoco aumenta los atrasos.
    5. Si un pedido no admite la espera de su grupo, se adelanta aunque genere un cambio adicional y la
       excepción se registra con su motivo.

    Devuelve (secuencia, excepciones) con excepciones = [(trabajo, motivo)].
    """
    grupos = defaultdict(list)
    for t in orden_edd(trabajos):
        grupos[_grupo(t)].append(t)
    orden = sorted(grupos, key=lambda g: (min(t.fecha_compromiso for t in grupos[g]), g))

    def plano(o):
        return [t for g in o for t in grupos[g]]

    def costo(o):
        r = simular(plano(o), estado, desde, **kw)[1]
        return (r["atrasadas"], r["atraso_total_dias"])

    base = costo(orden)
    montado = ("extrusora", estado.ultimo_molde)
    if montado in orden and orden[0] != montado:
        alt = [montado] + [g for g in orden if g != montado]
        if costo(alt) <= base:
            orden = alt
    if siguiente_grupo in orden and orden[-1] != siguiente_grupo and len(orden) > 1:
        alt = [g for g in orden if g != siguiente_grupo] + [siguiente_grupo]
        if costo(alt) <= costo(orden):
            orden = alt
    secuencia = plano(orden)
    excepciones = []
    for _ in range(len(secuencia)):
        asig, _r = simular(secuencia, estado, desde, **kw)
        atrasado = next((a.trabajo for a in asig if a.atraso_dias > 0 and a.trabajo not in [e[0] for e in excepciones]), None)
        if atrasado is None:
            break
        pos = secuencia.index(atrasado)
        destino = next((i for i, t in enumerate(secuencia) if t.maquina == atrasado.maquina), pos)
        if destino >= pos:
            excepciones.append((atrasado, "Ya está al frente de su máquina: el atraso no se evita reordenando."))
            continue
        antes = simular(secuencia, estado, desde, **kw)[1]
        prueba = secuencia[:destino] + [atrasado] + [t for t in secuencia[destino:] if t is not atrasado]
        despues = simular(prueba, estado, desde, **kw)[1]
        if (despues["atrasadas"], despues["atraso_total_dias"]) < (antes["atrasadas"], antes["atraso_total_dias"]):
            secuencia = prueba
            excepciones.append((atrasado, f"Fecha comprometida {atrasado.fecha_compromiso:%d/%m/%Y} no admite la espera "
                                          f"de su grupo: se adelanta aunque genere un cambio adicional."))
        else:
            excepciones.append((atrasado, "No admite espera, pero adelantarlo no reduce el atraso."))
    return secuencia, excepciones


def comparar_reglas(trabajos, estado, desde, horas_maquina=1.5, horas_molde=0.5, siguiente_grupo=None):
    """Programa con las tres reglas y devuelve el balance cambios frente a atraso."""
    kw = {"horas_maquina": horas_maquina, "horas_molde": horas_molde}
    edd = simular(orden_edd(trabajos), estado, desde, **kw)
    agr = simular(orden_agrupado(trabajos, estado, desde, **kw), estado, desde, **kw)
    sec, excepciones = orden_quincenal(trabajos, estado, desde, siguiente_grupo, **kw)
    quin = simular(sec, estado, desde, **kw)
    return {"edd": edd, "agrupado": agr, "quincenal": quin, "excepciones": excepciones}


# ---------------------------------------------------------------------------
# Promesa de entrega (ATP): primeras ventanas factibles
# ---------------------------------------------------------------------------

def ventanas_libres(maquina, pistas, estado, desde, cantidad=1, horizonte=180, solo_habiles=True, limite_planta=None):
    """Devuelve las ``cantidad`` primeras (fecha, pista) libres para la máquina.

    solo_habiles: no se vacía en domingo. limite_planta: función fecha → corridas por día de toda la
    planta (CapacidadPlanta) o None si no hay límite de planta."""
    ocupadas = set(estado.ocupadas)
    uso = defaultdict(int, estado.uso_maquina)
    resultado = []
    dia = desde
    for _ in range(horizonte):
        if solo_habiles and dia.weekday() == 6:
            dia += timedelta(days=1)
            continue
        while uso[(maquina, dia)] < estado.capacidad.get(maquina, 1):
            if limite_planta is not None:
                tope = limite_planta(dia)
                if tope is not None and sum(v for (m, d), v in uso.items() if d == dia) >= tope:
                    break
            libres = [p for p in pistas if (p, dia) not in ocupadas]
            if not libres:
                break
            resultado.append((dia, libres[0]))
            ocupadas.add((libres[0], dia))
            uso[(maquina, dia)] += 1
            if len(resultado) == cantidad:
                return resultado
        dia += timedelta(days=1)
    raise ValueError("Sin capacidad dentro del horizonte de programación.")
