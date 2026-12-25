@echo off
rem Starts the Rust prototype. It keeps its results and settings apart from the installed CleanFrame.
setlocal
for %%I in ("%~dp0..\..") do set "ROOT=%%~fI"
set "APP=%ROOT%\build\p14\studio\cleanframe-studio.exe"
if not exist "%APP%" (
    echo The prototype has not been built yet. Run this first:
    echo     pwsh "%~dp0tools\setup.ps1"
    pause
    exit /b 1
)
call "%~dp0tools\apart.cmd"
start "" "%APP%" --data "%ROOT%\build\p14\try\studio" %*
