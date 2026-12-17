@echo off
cd /d "%~dp0"
"C:\Program Files\nodejs\node.exe" scaffold\interface\grid05a\forge-city.mjs
if errorlevel 1 pause
