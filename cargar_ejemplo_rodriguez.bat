@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (echo Primero abri el programa con iniciar.bat & pause & exit /b)
.venv\Scripts\python.exe ejemplo_rodriguez.py
pause
