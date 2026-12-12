@echo off
chcp 65001 >nul
cd /d "%~dp0"
call "%~dp0scripts\python_top.bat"
if not defined PY (
  echo Python topilmadi. Avval ornatish.bat ni ishga tushiring.
  pause
  exit /b 1
)
"%PY%" main.py
pause
