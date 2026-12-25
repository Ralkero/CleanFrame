# Makes the installer from dist\CleanFrame. Run build_windows.ps1 first.
# Inno Setup is downloaded into build\, checked and unpacked there. It is not installed.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
. $PSScriptRoot/env.ps1
& $BuildPython packaging/build.py installer
if ($LASTEXITCODE) { throw 'The installer could not be made.' }
