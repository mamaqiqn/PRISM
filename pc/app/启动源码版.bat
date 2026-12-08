@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist "python.exe" (
  set PY=python.exe
) else (
  set PY=python
)
%PY% "%~dp0刷课助手.py"
if errorlevel 1 pause