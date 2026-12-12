@echo off
rem Sets PY to a working Python 3.11+ (full path), or leaves it empty.
rem Does not trust PATH alone: on a fresh Windows "python" is a Microsoft
rem Store shortcut that prints a message and runs nothing, and right after an
rem install the PATH of an open window is not updated yet.
set "PY="
for /f "delims=" %%P in ('py -3 -c "import sys;assert sys.version_info>=(3,11);print(sys.executable)" 2^>nul') do set "PY=%%P"
if defined PY goto :eof
for /f "delims=" %%P in ('python -c "import sys;assert sys.version_info>=(3,11);print(sys.executable)" 2^>nul') do set "PY=%%P"
if defined PY goto :eof
for %%V in (313 312 311) do (
  if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
  if not defined PY if exist "%ProgramFiles%\Python%%V\python.exe" set "PY=%ProgramFiles%\Python%%V\python.exe"
)
goto :eof
