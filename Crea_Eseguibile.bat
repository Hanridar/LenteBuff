@echo off
cd /d "%~dp0"
echo Crea LenteBuff.exe per Windows.
choice /C SN /M "Installare i componenti di compilazione in .build-venv (Internet necessario)?"
if errorlevel 2 exit /b 0
if exist ".build-venv\Scripts\python.exe" goto deps
where py >nul 2>nul
if errorlevel 1 goto python
py -3 -m venv .build-venv
if errorlevel 1 goto failed
goto deps
:python
python -m venv .build-venv
if errorlevel 1 goto failed
:deps
".build-venv\Scripts\python.exe" -m pip install numpy pyinstaller
if errorlevel 1 goto failed
".build-venv\Scripts\python.exe" -m unittest -q test_lente
if errorlevel 1 goto failed
".build-venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm --onefile --windowed --name LenteBuff --icon lentebuff.ico --add-data "lentebuff.ico;." lente_buff.py
if errorlevel 1 goto failed
".build-venv\Scripts\python.exe" raccogli_licenze.py
if errorlevel 1 goto failed
copy /Y LICENSE dist\LICENSE >nul
copy /Y CHANGELOG.md dist\CHANGELOG.md >nul
copy /Y README.md dist\README.md >nul
copy /Y LEGGIMI.txt dist\LEGGIMI.txt >nul
copy /Y README_EN.md dist\README_EN.md >nul
".build-venv\Scripts\python.exe" crea_release.py
if errorlevel 1 goto failed
echo Eseguibile creato: dist\LenteBuff.exe
echo ZIP e checksum per GitHub creati nella cartella del programma.
echo Per conservare i profili esistenti, copia impostazioni.json nella cartella dist.
pause
exit /b 0
:failed
echo Compilazione non riuscita. Copia il messaggio di errore.
pause
exit /b 1
