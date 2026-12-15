@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."
set "ROOT=%CD%"
echo === PhishGuard: medicion programada (se ejecuta UNA sola vez por PC) ===
echo Deja el agente de monitoreo esperando en segundo plano, tambien al reiniciar la PC.
echo Medira solo cuando el administrador programe una medicion en el panel.
echo.

set "PYW="
if exist "%ROOT%\.venv\Scripts\pythonw.exe" set "PYW=%ROOT%\.venv\Scripts\pythonw.exe"
if not defined PYW for /f "delims=" %%i in ('where pythonw 2^>nul') do if not defined PYW set "PYW=%%i"
if not defined PYW for /f "delims=" %%i in ('where pyw 2^>nul') do if not defined PYW set "PYW=%%i"
if not defined PYW (
  echo ERROR: no se encontro Python ^(pythonw.exe^). Instale Python y vuelva a ejecutar.
  pause
  exit /b 1
)
"%PYW%" -c "import httpx, psutil" || (
  echo ERROR: faltan librerias. Ejecute:  pip install httpx psutil
  pause
  exit /b 1
)

set "API_URL=http://localhost:8000"
set /p "API_URL=URL del servidor [%API_URL%]: "
set "PC_CODE="
set /p "PC_CODE=Codigo de estacion de ESTA PC (ej. PC-LYB-01): "
if not defined PC_CODE (
  echo ERROR: falta el codigo de estacion.
  pause
  exit /b 1
)

rem Detiene una copia anterior (reinstalacion o cambio de version).
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*monitor_agent.py*--programada*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"

set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "LAUNCH=%STARTUP%\PhishGuard medicion programada.cmd"
> "%LAUNCH%" echo @start "" "%PYW%" "%ROOT%\analysis\monitor_agent.py" --programada --mode endpoint --api-url "%API_URL%" --pc-code "%PC_CODE%"
start "" "%PYW%" "%ROOT%\analysis\monitor_agent.py" --programada --mode endpoint --api-url "%API_URL%" --pc-code "%PC_CODE%"

echo.
echo Comprobando el registro con el servidor...
timeout /t 8 /nobreak >nul
powershell -NoProfile -Command "Get-Content -Tail 4 -Encoding UTF8 '%ROOT%\data\monitor\programada_%PC_CODE%.log'"
echo.
echo Listo si arriba dice "Equipo registrado como %PC_CODE%".
echo Verifique en el panel, pagina Medicion, que esta PC figure con "Agente listo".
echo Para quitarlo: analysis\quitar_medicion_programada.bat
pause
