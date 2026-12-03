@echo off
chcp 65001 >nul
cd /d "%~dp0.."
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
echo === Monitor de hardware PhishGuard ===
echo La extension debe estar DESACTIVADA hasta que se anuncie la fase de operacion.
set "API_URL=http://localhost:8000"
set /p "API_URL=URL del servidor [%API_URL%]: "
set "PC_CODE="
set /p "PC_CODE=Codigo de estacion (ej. PC-LYB-01): "
"%PY%" analysis\monitor_agent.py --mode endpoint --api-url "%API_URL%" --pc-code "%PC_CODE%" %*
pause
