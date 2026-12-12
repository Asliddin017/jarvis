@echo off
chcp 65001 >nul
rem Kompyuter yoqilganda JARVIS o'zi ochilishi uchun Startup papkasiga kichik fayl yozadi.
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "TARGET=%STARTUP%\JARVIS_dokon.bat"
(
  echo @echo off
  echo rem Internet va mikrofon tayyor bo'lishini kutish
  echo timeout /t 20 /nobreak ^>nul
  echo start "JARVIS" /min "%~dp0ishga_tushirish.bat"
) > "%TARGET%"
if exist "%TARGET%" (
  echo Avtostart yoqildi. Kompyuter yoqilganda JARVIS 20 soniyadan keyin o'zi ochiladi.
) else (
  echo Xato: avtostart faylini yozib bo'lmadi.
)
pause
