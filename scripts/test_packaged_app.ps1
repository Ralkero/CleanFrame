# Tests the finished files in dist\ like a user would meet them. Run the build scripts first.
#   -Engine FOLDER   a CleanFrame data folder with an AI engine and models: also tests AI on this computer's hardware
#   -Install         also really installs, updates and removes the app for this user (refused if it is installed already)
#   -Only NAMES      only these tests, for example window,portable
#   -Preview         test dist\CleanFrame-UI-Preview instead
param([string]$Engine, [switch]$Install, [string[]]$Only, [switch]$Preview)
$ErrorActionPreference = 'Stop'
if ($Preview -and $Install) { throw 'There is no installer for the preview.' }
Set-Location (Split-Path $PSScriptRoot)
. $PSScriptRoot/env.ps1
$App = $Preview ? "$Dist/CleanFrame-UI-Preview" : "$Dist/CleanFrame"
$Version = & $BuildPython packaging/build.py version
& $BuildPython packaging/inspect_app.py $App
if ($LASTEXITCODE) { throw 'The content of the app is not right.' }

$env:UV_PROJECT_ENVIRONMENT = "$Root\build\testenv"
uv sync --quiet --frozen --no-dev --group drive
if ($LASTEXITCODE) { throw 'The test environment could not be prepared.' }
$Python = "$Root\build\testenv\Scripts\python.exe"
New-Item -ItemType Directory -Force build/reports | Out-Null
$Arguments = @('--app', $App, '--report', 'build/reports/packaged-tests.json',
    '--pictures', 'build/reports/pictures')
$Portable = $Preview ? "$Dist/CleanFrame-UI-Preview-Portable-$Version-x64.zip" : "$Dist/CleanFrame-Portable-$Version-x64.zip"
if (Test-Path $Portable) { $Arguments += '--portable', $Portable }
if ($Install) { $Arguments += '--setup', "$Dist/CleanFrame-Setup-$Version-x64.exe" }
if ($Engine) { $Arguments += '--engine', $Engine }
if ($Only) { $Arguments += @('--only') + $Only }
# On a desktop of its own, so no window appears here or takes the keyboard.
& $Python tools/hidden_desktop.py $Python packaging/test_app.py @Arguments
if ($LASTEXITCODE) { throw 'Some tests failed.' }
