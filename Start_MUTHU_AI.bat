@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title MUTHU AI
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONUTF8=1"
set "MUTHU_PORTABLE=1"
set "PY="

rem 1) portable Python that travels on the USB
if exist "tools\python\python.exe" set "PY=tools\python\python.exe"
if defined PY goto :check_py

rem 2) the Python launcher, then plain python (the Microsoft Store stub fails the version test below)
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY goto :check_py
where python >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY goto :check_py
goto :no_python

:check_py
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
if errorlevel 1 goto :no_python

%PY% launch.py %*
set "CODE=%ERRORLEVEL%"
if "%CODE%"=="0" exit /b 0
echo.
echo MUTHU AI stopped with code %CODE%.
pause
exit /b %CODE%

:no_python
echo.
echo Python 3.9 or newer was not found.
echo Put a portable Python in the folder tools\python\  (python.exe inside it),
echo or install Python from python.org. Details: docs\USB_SETUP.md
echo.
pause
exit /b 1
