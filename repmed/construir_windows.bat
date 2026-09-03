@echo off
REM Construye REPMED.exe en Windows. Requiere Python 3.11+ instalado SOLO en la
REM maquina que compila; el .exe resultante corre en cualquier Windows sin Python.
setlocal
cd /d "%~dp0"

py -3 --version >nul 2>&1 || (echo No encuentro Python. Instala Python 3.11 o superior desde python.org & exit /b 1)

echo [1/4] Instalando dependencias...
py -3 -m pip install --upgrade pip >nul
py -3 -m pip install -r requirements-dev.txt || exit /b 1

echo [2/4] Corriendo pruebas...
py -3 -m pytest tests -q || (echo Las pruebas fallaron; no construyo el ejecutable. & exit /b 1)

echo [3/4] Empaquetando con PyInstaller...
py -3 -m PyInstaller --noconfirm --clean --distpath dist\REPMED --workpath build empaquetado\REPMED.spec || exit /b 1

echo [4/4] Copiando archivos editables junto al ejecutable...
copy /y config_reglas.json dist\REPMED\ >nul
copy /y catalogo_pozos.csv dist\REPMED\ >nul
copy /y plantilla_repmed.xlsx dist\REPMED\ >nul
copy /y README.md dist\REPMED\LEEME.md >nul

echo.
echo Listo: dist\REPMED\REPMED.exe
echo Copia la carpeta dist\REPMED completa a la maquina de campo.
endlocal
