@echo off
chcp 65001 >nul
echo === PhishGuard: quitar la medicion programada de esta PC ===
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*monitor_agent.py*--programada*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\PhishGuard medicion programada.cmd" 2>nul
echo Agente detenido; ya no se iniciara con Windows. Los datos medidos se conservan.
pause
