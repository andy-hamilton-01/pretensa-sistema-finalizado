"""
Regla de combinación de longitudes por corrida (Capítulo V, apartado 5.2.1.3).

La regla no reemplaza la asignación de piezas que hoy hace la gerencia: la
completa con un ajuste final sobre el patrón de la hilera (el mismo en todas
las hileras de la pista).

1. Longitud útil = pista − mínimo técnico de la familia (vigueta y placa 1,70 m;
   losa hueca 3,75 m; poste 5,67 m; cordón 6,50 m).
2. Se ubican las piezas de los pedidos o de la reposición, como hoy.
3. Sobrante = longitud útil − suma de las piezas de la hilera.
4. Vigueta: si el sobrante alcanza para una pieza de stock más su corte (1,5 cm),
   se agrega esa pieza; si no, se alarga una pieza de stock hasta la longitud de
   catálogo que absorbe el sobrante. Solo longitudes de alta rotación (> 500
   unidades producidas en el año base) y sin cambiar en el año más del 5 % la
   producción de ninguna longitud.
5. Premoldeados: solo se agrega una pieza de medida estándar si cabe en el
   sobrante y el plan registra demanda o existencia baja de esa medida; las
   medidas del pedido no se modifican.

Las longitudes se manejan en milímetros enteros para evitar errores de redondeo (el corte es de 15 mm).
"""
from __future__ import annotations

from dataclasses import dataclass, field

PASO_CATALOGO_MM = 100  # la vigueta se vende de diez en diez centímetros


def mm(x):
    return int(round(float(x) * 1000))


@dataclass
class Ajuste:
    tipo: str  # "agregar" | "alargar" | "ninguno"
    origen_mm: int | None = None  # pieza alargada (alargar)
    destino_mm: int | None = None  # longitud agregada o nueva longitud de la pieza alargada
    piezas_por_hilera: int = 0
    absorbido_mm: int = 0

    def texto(self):
        m = lambda v: f"{v / 1000:.2f}".replace(".", ",")
        if self.tipo == "agregar":
            return f"Agregar {self.piezas_por_hilera} pieza(s) de {m(self.destino_mm)} m por hilera"
        if self.tipo == "alargar":
            return f"Alargar 1 pieza de {m(self.origen_mm)} m a {m(self.destino_mm)} m por hilera"
        return "Sin ajuste"


@dataclass
class ResultadoRegla:
    filas_antes: dict  # {mm: piezas por hilera}
    filas_despues: dict
    util_mm: int
    sobrante_antes_mm: int
    sobrante_despues_mm: int
    minimo_mm: int
    hileras: int
    ajustes: list = field(default_factory=list)
    motivo: str = ""

    @property
    def remanente_antes_m(self):
        return (self.minimo_mm + self.sobrante_antes_mm) / 1000

    @property
    def remanente_despues_m(self):
        return (self.minimo_mm + self.sobrante_despues_mm) / 1000

    @property
    def recuperado_m(self):
        """Metros de producto que gana la corrida: lo absorbido por hilera × hileras."""
        return (self.sobrante_antes_mm - self.sobrante_despues_mm) * self.hileras / 1000

    @property
    def ajustada(self):
        return any(a.tipo != "ninguno" for a in self.ajustes)

    def cambios_por_longitud(self):
        """{mm: piezas (en toda la corrida) que el ajuste suma (+) o resta (−) a cada longitud}."""
        cambios = {}
        for a in self.ajustes:
            if a.tipo == "agregar":
                cambios[a.destino_mm] = cambios.get(a.destino_mm, 0) + a.piezas_por_hilera * self.hileras
            elif a.tipo == "alargar":
                cambios[a.origen_mm] = cambios.get(a.origen_mm, 0) - self.hileras
                cambios[a.destino_mm] = cambios.get(a.destino_mm, 0) + self.hileras
        return cambios


def _cupo_ok(cupos, longitud_mm, piezas):
    """cupos: {mm: piezas que aún pueden cambiarse en el año} (None = sin control)."""
    if cupos is None:
        return True
    return cupos.get(longitud_mm, 0) >= piezas


def ajuste_por_regla(filas, longitud_pista_m, minimo_tecnico_m, hileras, es_vigueta=True, alta_rotacion=None,
                     cupos=None, estandar=None, ancho_corte_m=0.015, modificables=None, rango=None):
    """Aplica la regla a una hilera.

    filas: {longitud (m): piezas por hilera}. alta_rotacion: longitudes (m) de vigueta permitidas.
    cupos: {longitud (m): piezas que aún pueden cambiarse en el año} (tope del 5 %). estandar: medidas (m)
    de premoldeado con demanda o existencia baja. modificables: longitudes (m) de stock que pueden alargarse
    (por defecto todas). rango: (mín, máx) en m de las longitudes que admite la máquina.
    """
    actual = {mm(l): int(n) for l, n in filas.items() if int(n) > 0}
    util = mm(longitud_pista_m) - mm(minimo_tecnico_m)
    sobrante0 = util - sum(l * n for l, n in actual.items())
    res = ResultadoRegla(dict(actual), dict(actual), util, sobrante0, sobrante0, mm(minimo_tecnico_m), int(hileras))
    if sobrante0 < 0:
        res.motivo = "Las piezas superan la longitud útil."
        res.ajustes.append(Ajuste("ninguno"))
        return res
    kerf = mm(ancho_corte_m)
    cup = None if cupos is None else {mm(l): int(v) for l, v in cupos.items()}
    lo, hi = (mm(rango[0]), mm(rango[1])) if rango else (0, 10 ** 6)
    sobrante = sobrante0
    despues = dict(actual)

    if es_vigueta:
        permitidas = sorted({mm(l) for l in (alta_rotacion or [])}, reverse=True)
        if not permitidas:
            res.motivo = "Sin catálogo de longitudes de alta rotación."
            res.ajustes.append(Ajuste("ninguno"))
            return res
        # Paso 4a: agregar piezas de stock mientras quepan (la más larga que entra con su corte)
        while True:
            candidatas = [l for l in permitidas if lo <= l <= hi and l + kerf <= sobrante and _cupo_ok(cup, l, hileras)]
            if not candidatas:
                break
            l = candidatas[0]
            despues[l] = despues.get(l, 0) + 1
            sobrante -= l + kerf
            if cup is not None:
                cup[l] -= hileras
            if res.ajustes and res.ajustes[-1].tipo == "agregar" and res.ajustes[-1].destino_mm == l:
                res.ajustes[-1].piezas_por_hilera += 1
                res.ajustes[-1].absorbido_mm += l + kerf
            else:
                res.ajustes.append(Ajuste("agregar", destino_mm=l, piezas_por_hilera=1, absorbido_mm=l + kerf))
        # Paso 4b: alargar una pieza de stock hasta la longitud de catálogo que absorbe el sobrante
        if sobrante >= PASO_CATALOGO_MM:
            fuentes = [l for l in despues if despues[l] > 0 and (modificables is None or l in {mm(m) for m in modificables})]
            mejor = None
            for origen in fuentes:
                for destino in permitidas:
                    delta = destino - origen
                    if delta <= 0 or delta > sobrante or not lo <= destino <= hi:
                        continue
                    if not (_cupo_ok(cup, origen, hileras) and _cupo_ok(cup, destino, hileras)):
                        continue
                    # mayor absorción; luego destino que la corrida ya fabrica; luego la fuente con menos piezas
                    clave = (delta, destino in despues, -despues[origen], -origen)
                    if mejor is None or clave > mejor[0]:
                        mejor = (clave, origen, destino, delta)
            if mejor:
                _, origen, destino, delta = mejor
                despues[origen] -= 1
                if despues[origen] == 0:
                    del despues[origen]
                despues[destino] = despues.get(destino, 0) + 1
                sobrante -= delta
                res.ajustes.append(Ajuste("alargar", origen_mm=origen, destino_mm=destino, piezas_por_hilera=1,
                                          absorbido_mm=delta))
    else:
        medidas = sorted({mm(l) for l in (estandar or [])}, reverse=True)
        candidatas = [l for l in medidas if l + kerf <= sobrante]
        if candidatas:
            l = candidatas[0]
            n = sobrante // (l + kerf)
            despues[l] = despues.get(l, 0) + n
            sobrante -= n * (l + kerf)
            res.ajustes.append(Ajuste("agregar", destino_mm=l, piezas_por_hilera=n, absorbido_mm=n * (l + kerf)))
        elif not medidas:
            res.motivo = "Sin medidas estándar con demanda o existencia baja."
    res.filas_despues = despues
    res.sobrante_despues_mm = sobrante
    if not res.ajustes:
        res.ajustes.append(Ajuste("ninguno"))
        res.motivo = res.motivo or "El sobrante no admite ningún ajuste dentro de las condiciones."
    return res
