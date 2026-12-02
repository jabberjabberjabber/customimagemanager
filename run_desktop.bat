@echo off
rem Start the desktop app (the counterpart of run_desktop.sh). It connects to the
rem server at --url, or starts a private one on 127.0.0.1 when none is running.
cd /d "%~dp0"
set PYEXE=venv\Scripts\python.exe
if not exist %PYEXE% set PYEXE=python\python.exe
if not exist %PYEXE% set PYEXE=python
if exist tools set "PATH=%~dp0tools;%PATH%"
%PYEXE% -c "import dearpygui" 2>nul || %PYEXE% -m pip install -r requirements-desktop.txt
%PYEXE% -m desktop %*