@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONUTF8=1"
set "MUTHU_PORTABLE=1"
set "PY="
set "PYW="

rem Same Python search as Start_MUTHU_AI.bat, but we start the WINDOWLESS pythonw
if exist "tools\python\python.exe" set "PY=tools\python\python.exe"
if exist "tools\python\pythonw.exe" set "PYW=tools\python\pythonw.exe"
if defined PY goto :check_py

where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY set "PYW=pyw -3"
if defined PY goto :check_py
where python >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY set "PYW=pythonw"
if defined PY goto :check_py
goto :no_python

:check_py
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
if errorlevel 1 goto :no_python
if not defined PYW goto :no_pythonw

start "" %PYW% launch.py --silent
exit /b 0

:no_python
echo.
echo Python 3.9 or newer was not found.
echo Put a portable Python in tools\python\  or install Python from python.org. Details: docs\USB_SETUP.md
echo.
pause
exit /b 1

:no_pythonw
echo.
echo pythonw.exe (the windowless Python) was not found next to python.exe.
echo Use the full Windows embeddable package or a normal Python install. Details: docs\USB_SETUP.md
echo.
pause
exit /b 1
