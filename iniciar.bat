@echo off
chcp 65001 > nul
title Sistema PRETENSA
cd /d "%~dp0"
echo ============================================================
echo   Sistema web PRETENSA - Produccion, inventarios y pedidos
echo ============================================================

where py > nul 2>&1
if %errorlevel%==0 (set PY=py -3) else (set PY=python)

if not exist ".venv\Scripts\python.exe" (
  echo Creando el entorno virtual...
  %PY% -m venv .venv || (echo No se encontro Python 3.11 o superior. Instalelo desde python.org & pause & exit /b 1)
)
echo Instalando dependencias (solo la primera vez tarda)...
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt || (echo Error al instalar dependencias & pause & exit /b 1)

".venv\Scripts\python.exe" manage.py migrate --noinput
if not exist "db.sqlite3.listo" (
  ".venv\Scripts\python.exe" manage.py sembrar --demo && echo listo > db.sqlite3.listo
)

echo.
echo Abra http://127.0.0.1:8000  (usuario: gerencia / contrasena: pretensa2026)
echo Para detener el servidor presione Ctrl+C.
start "" http://127.0.0.1:8000
".venv\Scripts\python.exe" manage.py runserver 127.0.0.1:8000
pause
