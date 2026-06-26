@echo off
setlocal

rem Always start from this script's directory, so the project can be moved safely.
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src"

rem The verified project Conda environment on this machine.
set "CONDA_BAT=F:\anaconda\anaconda\condabin\conda.bat"
if not exist "%CONDA_BAT%" (
    echo [ISD] Conda was not found: %CONDA_BAT%
    echo [ISD] Please update CONDA_BAT in this script.
    pause
    exit /b 1
)

call "%CONDA_BAT%" run --no-capture-output -n isd-mvp python -m isd
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" echo [ISD] Program exited with code %EXIT_CODE%.
pause
exit /b %EXIT_CODE%
