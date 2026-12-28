@echo off
rem Genera dist_instalador\DesignCarp-Setup.exe: el instalable de DesignCarp para Windows.
cd /d "%~dp0"

if not exist .venv py -m venv .venv
.venv\Scripts\python -m pip install -q -r requirements.txt pyinstaller

echo.
echo Empaquetando la aplicacion con PyInstaller...
.venv\Scripts\python -m PyInstaller --name DesignCarp --onedir --noconfirm --windowed ^
  --add-data "web;web" --add-data "schema.sql;." ^
  app.py
if errorlevel 1 goto error

set ISCC="%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% (
  echo No se encontro Inno Setup. Instalalo con: winget install JRSoftware.InnoSetup
  goto error
)

echo.
echo Generando base de datos inicial con recetas sin precios...
.venv\Scripts\python scripts\generar_db_inicial.py
if errorlevel 1 goto error

echo.
echo Generando el instalador...
%ISCC% installer\DesignCarp.iss
if errorlevel 1 goto error

echo.
echo Listo: dist_instalador\DesignCarp-Setup.exe
pause
exit /b 0

:error
echo.
echo Hubo un error generando el instalador.
pause
exit /b 1
