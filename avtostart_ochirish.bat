@echo off
chcp 65001 >nul
set "TARGET=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\JARVIS_dokon.bat"
if exist "%TARGET%" (
  del "%TARGET%"
  echo Avtostart o'chirildi.
) else (
  echo Avtostart yoqilmagan edi.
)
pause
