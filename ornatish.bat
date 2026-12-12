@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo   JARVIS do'kon — o'rnatish
echo ============================================
echo.

call "%~dp0scripts\python_top.bat"
if defined PY goto :have_python

echo Python topilmadi. Python 3.13 o'rnatilmoqda (internet kerak)...
where winget >nul 2>nul
if %errorlevel%==0 (
  winget install -e --id Python.Python.3.13 --scope user --silent --accept-package-agreements --accept-source-agreements
  call "%~dp0scripts\python_top.bat"
)
if defined PY goto :have_python

echo winget orqali bo'lmadi. python.org dan yuklab olinmoqda...
curl -L --fail -o "%TEMP%\python-3.13-setup.exe" https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.exe
if errorlevel 1 goto :no_python
"%TEMP%\python-3.13-setup.exe" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_test=0
call "%~dp0scripts\python_top.bat"
if not defined PY goto :no_python

:have_python
echo Python: %PY%
echo.
echo Kerakli kutubxonalar o'rnatilmoqda (~400 MB, 3-10 daqiqa)...
"%PY%" -m pip install --upgrade pip
"%PY%" -m pip install -r requirements-dokon.txt
if errorlevel 1 (
  echo.
  echo XATO: kutubxonalarni o'rnatib bo'lmadi. Internetni tekshirib, qaytadan urinib ko'ring.
  pause
  exit /b 1
)
echo.
echo ============================================
echo   Tayyor! Endi ishga_tushirish.bat ni oching.
echo ============================================
pause
exit /b 0

:no_python
echo.
echo XATO: Python o'rnatilmadi. Internetni tekshiring yoki python.org dan
echo Python 3.13 ni qo'lda o'rnating ("Add python.exe to PATH" belgisi bilan).
pause
exit /b 1
