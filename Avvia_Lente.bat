@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto local
where py >nul 2>nul
if not errorlevel 1 (
    set "PY=py -3"
    goto check
)
where python >nul 2>nul
if not errorlevel 1 (
    set "PY=python"
    goto check
)
echo Python non trovato. Installa Python 3 con Tcl/Tk da python.org.
pause
exit /b 1
:local
set "PY=.venv\Scripts\python.exe"
:check
%PY% -c "import numpy, tkinter" >nul 2>nul
if not errorlevel 1 goto run
echo La lente richiede NumPy per il riconoscimento delle immagini.
echo Verrà installato solo in una cartella virtuale locale .venv.
choice /C SN /M "Vuoi procedere con l'installazione di NumPy (Internet necessario)?"
if errorlevel 2 exit /b 0
if exist ".venv\Scripts\python.exe" goto install
%PY% -m venv .venv
if errorlevel 1 goto failed
:install
set "PY=.venv\Scripts\python.exe"
%PY% -m pip install numpy
if errorlevel 1 goto failed
:run
%PY% lente_buff.py
if errorlevel 1 pause
exit /b
:failed
echo Installazione non riuscita. Copia il messaggio di errore.
pause
exit /b 1
