@echo off
title MUTHU AI - USB builder
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel%==0 ( python setup_usb.py %* & goto :done )
where py >nul 2>nul
if %errorlevel%==0 ( py -3 setup_usb.py %* & goto :done )
echo Python not found on this laptop. Install Python 3.11+ (tick "Add to PATH") and run again.
:done
pause
