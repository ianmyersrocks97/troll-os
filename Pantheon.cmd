@echo off
cd /d "%~dp0"
"C:\Users\ianmy\AppData\Local\Programs\Python\Python311\python.exe" -IB scaffold\workspace\forge_desk.py
if errorlevel 1 pause
