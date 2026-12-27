# Used by the other scripts. Python and all packages for building live in build\, apart from everything else here.
$Root = Split-Path $PSScriptRoot
$env:UV_PROJECT_ENVIRONMENT = "$Root\build\env"
$env:UV_PYTHON_INSTALL_DIR = "$Root\build\python"
$env:UV_PYTHON_PREFERENCE = 'only-managed'
$env:UV_PYTHON = '3.12.13'
$env:PYTHONUTF8 = '1'
$Dist = $env:CLEANFRAME_DIST ? $env:CLEANFRAME_DIST : 'dist'  # Where finished files go.
$BuildPython = "$Root\build\env\Scripts\python.exe"
