# Builds dist\CleanFrame\CleanFrame.exe, or the same below CLEANFRAME_DIST, in an environment of its own. See BUILDING.md.
#   -Clean     start from nothing
#   -Preview   build dist\CleanFrame-UI-Preview instead, with a name of its own
param([switch]$Clean, [switch]$Preview)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-Location (Split-Path $PSScriptRoot)
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw 'This needs uv, which manages the Python environment: https://docs.astral.sh/uv/getting-started/installation/'
}
if ($Clean) { Remove-Item -Recurse -Force build/env, build/pyinstaller, ($env:CLEANFRAME_DIST ? $env:CLEANFRAME_DIST : 'dist') -ErrorAction SilentlyContinue }
. $PSScriptRoot/env.ps1
uv sync --frozen --no-dev --group package --no-editable --reinstall-package cleanframe
if ($LASTEXITCODE) { throw 'The build environment could not be prepared.' }
& $BuildPython packaging/build.py app $(if ($Preview) { '--preview' })
if ($LASTEXITCODE) { throw 'The build failed.' }
