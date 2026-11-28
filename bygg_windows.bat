@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ===============================================
echo  Bygger ErgTrener.exe
echo ===============================================
echo.

rem Finn Python: helst py-starteren, ellers python i PATH
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo Fant ikke Python. Installer Python 3.13 fra https://www.python.org/downloads/
    echo og huk av for "Add python.exe to PATH" i installasjonen. Kjor deretter denne filen paa nytt.
    pause
    exit /b 1
)

if not exist venv\Scripts\python.exe (
    echo Lager eget Python-miljo i mappen venv ...
    %PY% -m venv venv || goto :feil
)

echo Installerer pakker (tar noen minutter forste gang) ...
venv\Scripts\python.exe -m pip install --upgrade pip || goto :feil
venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller || goto :feil

echo.
echo Bygger ...
venv\Scripts\python.exe -m PyInstaller --noconfirm trainer_app_windows.spec || goto :feil

echo.
echo ===============================================
echo  Ferdig! Appen ligger i:
echo  %CD%\dist\ErgTrener\ErgTrener.exe
echo ===============================================
start "" "%CD%\dist\ErgTrener"
pause
exit /b 0

:feil
echo.
echo Noe gikk galt - se meldingene over.
pause
exit /b 1
