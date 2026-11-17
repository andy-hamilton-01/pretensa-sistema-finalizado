"""Ejecutor de pruebas que, además del resultado habitual, guarda cada caso en un JSON.

Uso:  python manage.py test tests --testrunner tests.runner.RunnerConRegistro
Variable de entorno RESULTADOS_JSON: ruta del archivo (por defecto docs/pruebas/resultados_pruebas.json).
"""
import json
import os
import time
import unittest
from pathlib import Path

from django.test.runner import DiscoverRunner


class ResultadoConRegistro(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.registro, self._inicio, self._fallos_sub = {}, {}, {}

    def _ficha(self, test):
        return {"prueba": test.id(), "doc": (test._testMethodDoc or "").strip(), "estado": "ok", "detalle": "", "segundos": 0.0}

    def startTest(self, test):
        self._inicio[test.id()] = time.perf_counter()
        self.registro[test.id()] = self._ficha(test)
        super().startTest(test)

    def stopTest(self, test):
        f = self.registro.get(test.id())
        if f:
            f["segundos"] = round(time.perf_counter() - self._inicio.get(test.id(), time.perf_counter()), 3)
        super().stopTest(test)

    def _marcar(self, test, estado, err):
        f = self.registro.setdefault(test.id(), self._ficha(test))
        f["estado"] = estado
        f["detalle"] = (f["detalle"] + "\n" + self._exc_info_to_string(err, test).strip().splitlines()[-1])[-800:]

    def addFailure(self, test, err):
        self._marcar(test, "falla", err)
        super().addFailure(test, err)

    def addError(self, test, err):
        self._marcar(test, "error", err)
        super().addError(test, err)

    def addSkip(self, test, reason):
        self.registro.setdefault(test.id(), self._ficha(test))["estado"] = "omitida"
        super().addSkip(test, reason)

    def addSubTest(self, test, subtest, err):
        if err is not None:
            estado = "falla" if issubclass(err[0], test.failureException) else "error"
            self._marcar(test, estado, err)
            self.registro[test.id()]["detalle"] += f" [{subtest._subDescription()}]"
        super().addSubTest(test, subtest, err)


class RunnerConRegistro(DiscoverRunner):
    def get_resultclass(self):
        return ResultadoConRegistro

    def run_suite(self, suite, **kwargs):
        resultado = super().run_suite(suite, **kwargs)
        ruta = Path(os.environ.get("RESULTADOS_JSON", "docs/pruebas/resultados_pruebas.json"))
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(list(resultado.registro.values()), ensure_ascii=False, indent=1))
        return resultado
