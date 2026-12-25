# Everything for a release, from the tests to the checksums. Logs go to build\logs, files to dist\.
#   -Clean     start from nothing
#   -Engine    see test_packaged_app.ps1
#   -Install   see test_packaged_app.ps1
param([switch]$Clean, [string]$Engine, [switch]$Install)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
New-Item -ItemType Directory -Force build/logs | Out-Null

function Invoke-Step([string]$Name, [scriptblock]$Command) {
    Write-Host "== $Name"
    & $Command 2>&1 | Tee-Object -FilePath "build/logs/$Name.log"
}

Invoke-Step 'app' { & scripts/build_windows.ps1 -Clean:$Clean }
Invoke-Step 'portable' { & scripts/build_portable.ps1 }
Invoke-Step 'installer' { & scripts/build_installer.ps1 }
. $PSScriptRoot/env.ps1
foreach ($What in 'sources', 'checksums') {
    Invoke-Step $What {
        & $BuildPython packaging/build.py $What
        if ($LASTEXITCODE) { throw "$What failed." }
    }
}
Invoke-Step 'tests' { & scripts/test_packaged_app.ps1 -Engine $Engine -Install:$Install }
