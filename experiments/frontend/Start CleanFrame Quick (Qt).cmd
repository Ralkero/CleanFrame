@echo off
rem Starts the Qt Quick prototype. It keeps its results and settings apart from the installed CleanFrame.
setlocal
for %%I in ("%~dp0..\..") do set "ROOT=%%~fI"
if not exist "%ROOT%\.venv\Scripts\pythonw.exe" (
    echo The Python environment of the project is missing, see README.md.
    pause
    exit /b 1
)
call "%~dp0tools\apart.cmd"
start "" "%ROOT%\.venv\Scripts\pythonw.exe" "%~dp0quick\main.py" %*
