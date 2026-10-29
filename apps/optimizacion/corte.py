"""
Combinación de longitudes por corrida: problema de corte unidimensional.

Idea central (por qué una corrida equivale a una barra)
-------------------------------------------------------
En una pista todas las hileras se cortan con el MISMO patrón. Si el patrón
lleva ``a`` piezas de longitud ``l`` por hilera y la corrida tiene ``h``
hileras, se obtienen ``a × h`` piezas. Por eso una corrida se modela como una
sola "barra" de longitud útil ``U`` y la demanda se expresa en
"posiciones por hilera":

    n_i = techo(d_i / h)

donde ``d_i`` son las piezas pedidas de la longitud ``i``. Las piezas que
sobran por el redondeo (n_i·h − d_i) van a stock.

Longitud útil de la hilera
--------------------------
    U = L_pista − mínimo técnico − muestra de laboratorio
y cada pieza ocupa ``l_i + ancho de corte``. Mientras no se mida en campo,
el mínimo técnico de la familia (percentil 5 del remanente de 2025) ya
incluye el inicio y fin de pista, los cortes y la muestra, por eso el ancho
de corte y la muestra valen 0 por defecto.

Remanente por hilera = L_pista − Σ (longitud de las piezas del patrón).
Remanente evitable   = remanente − mínimo técnico (nunca negativo).

Métodos
-------
1. Heurísticas FFD y BFD (First/Best Fit Decreasing): rápidas, sin solver.
2. Gilmore–Gomory (1961): generación de columnas. El problema maestro
   (programación lineal) minimiza el número de corridas; el subproblema
   (mochila acotada) busca el patrón con costo reducido negativo usando los
   precios duales. Al final se resuelve el maestro en enteros con los
   patrones generados (PuLP + CBC).
3. Relleno opcional: el sobrante de cada patrón se llena con longitudes de
   stock (p. ej. las del rango de VP 1) mediante una mochila no acotada.

Todas las longitudes se manejan en centímetros enteros para evitar errores
de redondeo con decimales.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

try:  # PuLP es opcional: si no está, se usa la mejor heurística
    import pulp

    HAY_PULP = True
except Exception:  # pragma: no cover
    pulp = None
    HAY_PULP = False


def a_cm(metros) -> int:
    return int(round(float(metros) * 100))


def a_m(cm: int) -> float:
    return round(cm / 100.0, 2)


@dataclass
class Demanda:
    longitud_m: float
    piezas: int
    referencia: str = ""  # p. ej. código SO o "stock"


@dataclass
class CorridaPropuesta:
    """Una corrida (una pista) con su patrón por hilera."""

    patron: dict  # longitud_cm -> piezas por hilera
    relleno: dict = field(default_factory=dict)  # longitud_cm -> piezas por hilera de stock
    longitud_pista_cm: int = 0
    hileras: int = 1
    minimo_tecnico_cm: int = 0

    @property
    def usado_cm(self):
        return sum(l * a for l, a in self.patron.items()) + sum(l * a for l, a in self.relleno.items())

    @property
    def piezas_por_hilera(self):
        return sum(self.patron.values()) + sum(self.relleno.values())

    @property
    def remanente_por_hilera_m(self):
        return a_m(self.longitud_pista_cm - self.usado_cm)

    @property
    def evitable_por_hilera_m(self):
        return max(0.0, round(self.remanente_por_hilera_m - a_m(self.minimo_tecnico_cm), 2))

    @property
    def remanente_total_m(self):
        return round(self.remanente_por_hilera_m * self.hileras, 2)

    @property
    def evitable_total_m(self):
        return round(self.evitable_por_hilera_m * self.hileras, 2)

    def filas(self):
        """Patrón listo para mostrar: longitud, piezas/hilera, piezas totales, origen."""
        L = self.longitud_pista_cm or 1
        out = [
            {"longitud": a_m(l), "por_hilera": a, "total": a * self.hileras, "origen": "pedido",
             "pct": round(100 * l * a / L, 2)}
            for l, a in sorted(self.patron.items(), reverse=True)
        ]
        out += [
            {"longitud": a_m(l), "por_hilera": a, "total": a * self.hileras, "origen": "relleno a stock",
             "pct": round(100 * l * a / L, 2)}
            for l, a in sorted(self.relleno.items(), reverse=True)
        ]
        return out


@dataclass
class ResultadoCorte:
    metodo: str
    corridas: list
    hileras: int
    longitud_pista_m: float
    longitud_util_m: float
    minimo_tecnico_m: float
    excedente_a_stock: dict  # longitud_m -> piezas producidas de más por el redondeo
    nota: str = ""

    @property
    def numero_corridas(self):
        return len(self.corridas)

    @property
    def remanente_total_m(self):
        return round(sum(c.remanente_total_m for c in self.corridas), 2)

    @property
    def evitable_total_m(self):
        return round(sum(c.evitable_total_m for c in self.corridas), 2)

    @property
    def remanente_max_hilera_m(self):
        return max((c.remanente_por_hilera_m for c in self.corridas), default=0.0)

    @property
    def remanente_medio_hilera_m(self):
        if not self.corridas:
            return 0.0
        return round(sum(c.remanente_por_hilera_m for c in self.corridas) / len(self.corridas), 2)

    @property
    def ml_producidos(self):
        return round(sum(c.usado_cm * c.hileras for c in self.corridas) / 100.0, 2)

    @property
    def porcentaje_remanente(self):
        total = self.ml_producidos + self.remanente_total_m
        return round(100 * self.remanente_total_m / total, 2) if total else 0.0


# ---------------------------------------------------------------------------
# Preparación de datos
# ---------------------------------------------------------------------------

def posiciones_por_hilera(demandas, hileras):
    """Agrupa la demanda por longitud y la convierte a posiciones por hilera."""
    piezas = Counter()
    for d in demandas:
        if d.piezas > 0:
            piezas[a_cm(d.longitud_m)] += int(d.piezas)
    n = {l: math.ceil(p / hileras) for l, p in piezas.items()}
    excedente = {a_m(l): n[l] * hileras - piezas[l] for l in n if n[l] * hileras - piezas[l] > 0}
    return n, excedente


def capacidad_util_cm(longitud_pista_m, minimo_tecnico_m, muestra_m=0.0):
    return a_cm(longitud_pista_m) - a_cm(minimo_tecnico_m) - a_cm(muestra_m)


# ---------------------------------------------------------------------------
# 1. Heurísticas
# ---------------------------------------------------------------------------

def _expandir(n):
    """Lista de piezas (una por posición), de la más larga a la más corta."""
    lista = []
    for l, k in sorted(n.items(), reverse=True):
        lista.extend([l] * k)
    return lista


def ffd(n, capacidad_cm, kerf_cm=0):
    """First Fit Decreasing: cada pieza va a la primera corrida donde cabe."""
    corridas, libres = [], []
    for l in _expandir(n):
        ocupa = l + kerf_cm
        for i, libre in enumerate(libres):
            if ocupa <= libre:
                corridas[i][l] += 1
                libres[i] -= ocupa
                break
        else:
            if ocupa > capacidad_cm:
                raise ValueError(f"La pieza de {a_m(l)} m no cabe en la longitud útil de la hilera.")
            corridas.append(Counter({l: 1}))
            libres.append(capacidad_cm - ocupa)
    return [dict(c) for c in corridas]


def bfd(n, capacidad_cm, kerf_cm=0):
    """Best Fit Decreasing: cada pieza va a la corrida donde deja menos sobrante."""
    corridas, libres = [], []
    for l in _expandir(n):
        ocupa = l + kerf_cm
        mejor, holgura = None, None
        for i, libre in enumerate(libres):
            if ocupa <= libre and (holgura is None or libre - ocupa < holgura):
                mejor, holgura = i, libre - ocupa
        if mejor is None:
            if ocupa > capacidad_cm:
                raise ValueError(f"La pieza de {a_m(l)} m no cabe en la longitud útil de la hilera.")
            corridas.append(Counter({l: 1}))
            libres.append(capacidad_cm - ocupa)
        else:
            corridas[mejor][l] += 1
            libres[mejor] -= ocupa
    return [dict(c) for c in corridas]


# ---------------------------------------------------------------------------
# 2. Gilmore–Gomory con PuLP
# ---------------------------------------------------------------------------

def _resolver(prob, tiempo):
    solver = pulp.PULP_CBC_CMD(msg=False, timeLimit=tiempo)
    prob.solve(solver)
    return pulp.LpStatus[prob.status]


def _mochila(longitudes, duales, cotas, capacidad_cm, kerf_cm, tiempo):
    """Subproblema de Gilmore–Gomory: patrón de máximo valor dual (mochila acotada)."""
    prob = pulp.LpProblem("patron", pulp.LpMaximize)
    a = {l: pulp.LpVariable(f"a_{l}", 0, cotas[l], cat="Integer") for l in longitudes}
    prob += pulp.lpSum(duales[l] * a[l] for l in longitudes)
    prob += pulp.lpSum((l + kerf_cm) * a[l] for l in longitudes) <= capacidad_cm
    _resolver(prob, tiempo)
    patron = {l: int(round(a[l].value() or 0)) for l in longitudes}
    valor = sum(duales[l] * patron[l] for l in longitudes)
    return {l: k for l, k in patron.items() if k > 0}, valor


def gilmore_gomory(n, capacidad_cm, kerf_cm=0, iteraciones=60, tiempo=20):
    """Devuelve la lista de patrones (uno por corrida) de mínimo número de corridas."""
    longitudes = sorted(n)
    cotas = {l: min(n[l], (capacidad_cm // (l + kerf_cm))) for l in longitudes}
    if any(c == 0 for c in cotas.values()):
        raise ValueError("Hay piezas más largas que la longitud útil de la hilera.")

    # Columnas iniciales: patrones homogéneos + los de FFD
    patrones = [{l: cotas[l]} for l in longitudes]
    for p in ffd(n, capacidad_cm, kerf_cm):
        if p not in patrones:
            patrones.append(p)

    for _ in range(iteraciones):
        maestro = pulp.LpProblem("maestro", pulp.LpMinimize)
        y = [pulp.LpVariable(f"y_{j}", 0) for j in range(len(patrones))]
        maestro += pulp.lpSum(y)
        for l in longitudes:
            maestro += (pulp.lpSum(p.get(l, 0) * y[j] for j, p in enumerate(patrones)) >= n[l], f"d_{l}")
        _resolver(maestro, tiempo)
        duales = {l: (maestro.constraints[f"d_{l}"].pi or 0.0) for l in longitudes}
        nuevo, valor = _mochila(longitudes, duales, cotas, capacidad_cm, kerf_cm, tiempo)
        if valor <= 1 + 1e-6 or not nuevo or nuevo in patrones:
            break  # ningún patrón mejora el LP: óptimo de la relajación
        patrones.append(nuevo)

    # Fase entera 1: mínimo número de corridas con los patrones generados
    entero = pulp.LpProblem("entero", pulp.LpMinimize)
    y = [pulp.LpVariable(f"y_{j}", 0, cat="Integer") for j in range(len(patrones))]
    entero += pulp.lpSum(y)
    for l in longitudes:
        entero += pulp.lpSum(p.get(l, 0) * y[j] for j, p in enumerate(patrones)) >= n[l]
    estado = _resolver(entero, tiempo)
    if estado not in ("Optimal", "Not Solved"):
        raise RuntimeError(f"El solver no encontró solución ({estado}).")
    minimo = int(round(sum(v.value() or 0 for v in y)))

    # Fase entera 2: con ese número de corridas, mínima sobreproducción
    fase2 = pulp.LpProblem("fase2", pulp.LpMinimize)
    y2 = [pulp.LpVariable(f"z_{j}", 0, cat="Integer") for j in range(len(patrones))]
    fase2 += pulp.lpSum(l * pulp.lpSum(p.get(l, 0) * y2[j] for j, p in enumerate(patrones)) for l in longitudes)
    fase2 += pulp.lpSum(y2) <= minimo
    for l in longitudes:
        fase2 += pulp.lpSum(p.get(l, 0) * y2[j] for j, p in enumerate(patrones)) >= n[l]
    if _resolver(fase2, tiempo) == "Optimal":
        y = y2

    corridas = []
    for j, var in enumerate(y):
        corridas.extend(dict(patrones[j]) for _ in range(int(round(var.value() or 0))))
    return _quitar_sobreproduccion(corridas, n)


def _quitar_sobreproduccion(corridas, n):
    """Retira las posiciones que exceden la demanda (los patrones usan '≥')."""
    producido = Counter()
    for c in corridas:
        producido.update(c)
    for l, k in producido.items():
        exceso = k - n.get(l, 0)
        for c in sorted(corridas, key=lambda c: -c.get(l, 0)):
            while exceso > 0 and c.get(l, 0) > 0:
                c[l] -= 1
                exceso -= 1
            if c.get(l) == 0:
                c.pop(l)
    return [c for c in corridas if c]


# ---------------------------------------------------------------------------
# 3. Relleno con longitudes de stock
# ---------------------------------------------------------------------------

def rellenar(sobrante_cm, longitudes_cm, kerf_cm=0):
    """Mochila no acotada: llena el sobrante con longitudes de stock.

    Maximiza la longitud aprovechada; ante empate prefiere menos piezas.
    """
    if sobrante_cm <= 0 or not longitudes_cm:
        return {}
    mejor = [(0, 0)] * (sobrante_cm + 1)  # (longitud usada, -piezas)
    eleccion = [None] * (sobrante_cm + 1)
    for c in range(1, sobrante_cm + 1):
        mejor[c], eleccion[c] = mejor[c - 1], None
        for l in longitudes_cm:
            ocupa = l + kerf_cm
            if ocupa <= c:
                cand = (mejor[c - ocupa][0] + l, mejor[c - ocupa][1] - 1)
                if cand > mejor[c]:
                    mejor[c], eleccion[c] = cand, l
    resultado, c = Counter(), sobrante_cm
    while c > 0:
        l = eleccion[c]
        if l is None:
            c -= 1
            continue
        resultado[l] += 1
        c -= l + kerf_cm
    return dict(resultado)


# ---------------------------------------------------------------------------
# Función principal
# ---------------------------------------------------------------------------

def resolver(demandas, longitud_pista_m, hileras, minimo_tecnico_m, ancho_corte_m=0.0,
             muestra_m=0.0, metodo="auto", relleno_m=None):
    """Propone las corridas y el patrón por hilera para una demanda.

    metodo: "ffd", "bfd", "optimo" o "auto" (óptimo si hay PuLP; si no, la
    mejor heurística). El resultado nunca es peor que FFD.
    """
    if hileras < 1:
        raise ValueError("La corrida debe tener al menos una hilera.")
    n, excedente = posiciones_por_hilera(demandas, hileras)
    if not n:
        raise ValueError("No hay piezas que cortar.")
    cap = capacidad_util_cm(longitud_pista_m, minimo_tecnico_m, muestra_m)
    kerf = a_cm(ancho_corte_m)
    nota = ""

    base_ffd = ffd(n, cap, kerf)
    if metodo == "ffd":
        patrones, nombre = base_ffd, "FFD (First Fit Decreasing)"
    elif metodo == "bfd":
        patrones, nombre = bfd(n, cap, kerf), "BFD (Best Fit Decreasing)"
    else:
        candidatos = [(base_ffd, "FFD (First Fit Decreasing)"), (bfd(n, cap, kerf), "BFD (Best Fit Decreasing)")]
        if HAY_PULP and metodo in ("auto", "optimo"):
            try:
                candidatos.insert(0, (gilmore_gomory(n, cap, kerf), "Gilmore–Gomory (generación de columnas + PuLP/CBC)"))
            except Exception as exc:  # pragma: no cover - respaldo
                nota = f"El solver no pudo resolver ({exc}); se usó la mejor heurística."
        elif metodo == "optimo":
            nota = "PuLP no está instalado; se usó la mejor heurística."
        patrones, nombre = min(candidatos, key=lambda x: len(x[0]))

    longitud_pista_cm = a_cm(longitud_pista_m)
    corridas = [
        CorridaPropuesta(patron=p, longitud_pista_cm=longitud_pista_cm, hileras=hileras,
                         minimo_tecnico_cm=a_cm(minimo_tecnico_m) + a_cm(muestra_m) + kerf * sum(p.values()))
        for p in patrones
    ]
    if relleno_m:
        candidatos = sorted({a_cm(x) for x in relleno_m if float(x) > 0})
        for c in corridas:
            usado = sum((l + kerf) * a for l, a in c.patron.items())
            c.relleno = rellenar(cap - usado, candidatos, kerf)
            c.minimo_tecnico_cm += kerf * sum(c.relleno.values())

    # Orden: corridas más llenas primero
    corridas.sort(key=lambda c: c.remanente_por_hilera_m)
    return ResultadoCorte(
        metodo=nombre, corridas=corridas, hileras=hileras, longitud_pista_m=float(longitud_pista_m),
        longitud_util_m=a_m(cap), minimo_tecnico_m=float(minimo_tecnico_m), excedente_a_stock=excedente, nota=nota,
    )


def comparar(demandas, longitud_pista_m, hileras, minimo_tecnico_m, **kw):
    """Resultado óptimo frente a la heurística FFD (para mostrar el ahorro)."""
    optimo = resolver(demandas, longitud_pista_m, hileras, minimo_tecnico_m, metodo="auto", **kw)
    heuristica = resolver(demandas, longitud_pista_m, hileras, minimo_tecnico_m, metodo="ffd", **kw)
    return optimo, heuristica
