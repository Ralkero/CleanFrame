# Packs dist\CleanFrame into a zip that runs from any folder. Run build_windows.ps1 first.
#   -Preview   pack dist\CleanFrame-UI-Preview instead
param([switch]$Preview)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
. $PSScriptRoot/env.ps1
& $BuildPython packaging/build.py portable $(if ($Preview) { '--preview' })
if ($LASTEXITCODE) { throw 'The portable version could not be made.' }
