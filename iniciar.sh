#!/usr/bin/env bash
# Sistema web PRETENSA — arranque en Linux o macOS
set -e
cd "$(dirname "$0")"
echo "============================================================"
echo "  Sistema web PRETENSA - Producción, inventarios y pedidos"
echo "============================================================"
PY=${PYTHON:-python3}
if [ ! -x ".venv/bin/python" ]; then
  echo "Creando el entorno virtual..."
  "$PY" -m venv .venv
fi
echo "Instalando dependencias (solo la primera vez tarda)..."
.venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt
.venv/bin/python manage.py migrate --noinput
if [ ! -f db.sqlite3.listo ]; then
  .venv/bin/python manage.py sembrar --demo && echo listo > db.sqlite3.listo
fi
echo
echo "Abra http://127.0.0.1:8000  (usuario: gerencia / contraseña: pretensa2026)"
echo "Para detener el servidor presione Ctrl+C."
( sleep 2; (command -v xdg-open >/dev/null && xdg-open http://127.0.0.1:8000) || (command -v open >/dev/null && open http://127.0.0.1:8000) ) >/dev/null 2>&1 &
exec .venv/bin/python manage.py runserver 127.0.0.1:8000
