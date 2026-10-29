@echo off
title Sistema PRETENSA
cd /d "%~dp0"
echo ============================================================
echo   Sistema web PRETENSA - Produccion, inventarios y pedidos
echo ============================================================
echo.

if not exist "manage.py" (
  echo ERROR: no se encuentra manage.py.
  echo Descomprima primero el .zip con clic derecho - Extraer todo,
  echo y ejecute iniciar.bat desde la carpeta extraida.
  goto :error
)

rem --- 1. Buscar Python (lanzador py o python) ---
set "PY="
py -3 --version >nul 2>&1 && set "PY=py -3"
if not defined PY (
  python --version >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo ERROR: Windows no encuentra Python.
  echo Reinstale Python desde https://www.python.org/downloads/
  echo y marque la casilla "Add python.exe to PATH".
  goto :error
)
echo Python encontrado:
%PY% --version

rem --- 2. Verificar version 3.10 o superior (Django 5 lo exige) ---
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
  echo ERROR: su Python es muy antiguo. Se necesita la version 3.10 o superior.
  echo Instale la ultima version desde https://www.python.org/downloads/
  goto :error
)

rem --- 3. Entorno virtual ---
if not exist ".venv\Scripts\python.exe" (
  echo.
  echo [1/4] Creando el entorno virtual...
  %PY% -m venv .venv
  if errorlevel 1 goto :error
)

rem --- 4. Dependencias ---
echo.
echo [2/4] Instalando dependencias. La primera vez tarda 1 a 3 minutos y necesita internet...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 (
  echo ERROR al instalar dependencias. Revise su conexion a internet.
  goto :error
)

rem --- 5. Base de datos ---
echo.
echo [3/4] Preparando la base de datos...
".venv\Scripts\python.exe" manage.py migrate --noinput
if errorlevel 1 goto :error
if not exist "db.sqlite3.listo" (
  ".venv\Scripts\python.exe" manage.py sembrar --demo
  if errorlevel 1 goto :error
  echo listo> db.sqlite3.listo
)

rem --- 6. Servidor ---
echo.
echo [4/4] Servidor iniciado.
echo ------------------------------------------------------------
echo   Abra en el navegador:  http://127.0.0.1:8000
echo   Usuario: gerencia      Contrasena: pretensa2026
echo   NO cierre esta ventana mientras usa el sistema.
echo   Para apagarlo presione Ctrl+C o cierre la ventana.
echo ------------------------------------------------------------
start "" "http://127.0.0.1:8000"
".venv\Scripts\python.exe" manage.py runserver 127.0.0.1:8000
echo.
echo El servidor se detuvo.
pause
exit /b 0

:error
echo.
echo ************************************************************
echo  No se pudo iniciar. Saque una captura de esta ventana.
echo ************************************************************
pause
exit /b 1
