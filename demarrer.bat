@echo off
setlocal
set "PYTHONIOENCODING=utf-8"
cd /d "%~dp0"
if exist "%~dp0Any2Any.exe" (
  "%~dp0Any2Any.exe" %*
  exit /b
)
rem Each %errorlevel% is read on its own line: inside a parenthesised block cmd
rem would expand it once, before the command that sets it has run.
set "PY="
where py >nul 2>nul
if %errorlevel%==0 set "PY=py -3"
if defined PY goto :found
where python >nul 2>nul
if %errorlevel%==0 set "PY=python"
:found
if not defined PY goto :nopython
%PY% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 goto :oldpython
%PY% app\server.py --profile unified %*
if errorlevel 1 pause
exit /b

rem Console messages stay accent-free: a .bat is read in the active code page.
:nopython
echo Python 3.10 ou plus recent est requis : https://www.python.org/downloads/windows/
echo Python 3.10 or newer is required: https://www.python.org/downloads/windows/
echo.
echo Cochez "Add python.exe to PATH" pendant l'installation.
echo Tick "Add python.exe to PATH" during the installation.
pause
exit /b 1

:oldpython
echo Le Python trouve est trop ancien : Any2Any demande la version 3.10 ou plus recente.
echo The Python found is too old: Any2Any needs version 3.10 or newer.
%PY% -V
pause
exit /b 1
