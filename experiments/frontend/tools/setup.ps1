# Gets what the prototypes need and builds them, all inside the git-ignored folder build\p14. Nothing is installed.
#     pwsh experiments/frontend/tools/setup.ps1 [-NoBuild]
# Needed beforehand: the project's own .venv (see README), and for the Rust window rustup with the MSVC build tools.
param([switch]$NoBuild)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..\..").Path
$p14 = "$root\build\p14"
New-Item -ItemType Directory -Force "$p14\dl" | Out-Null

if (-not (Test-Path "$p14\ffmpeg\bin\avcodec-62.dll")) {
    # FFmpeg 8.1, LGPL, shared libraries. The project publishes no fixed address for a build, so the hash is only shown.
    $zip = "$p14\dl\ff.zip"
    Invoke-WebRequest 'https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-n8.1-latest-win64-lgpl-shared-8.1.zip' -OutFile $zip
    "FFmpeg: $((Get-FileHash $zip).Hash)"
    Expand-Archive $zip "$p14\ffmpeg.new" -Force
    New-Item -ItemType Directory -Force "$p14\ffmpeg" | Out-Null
    Move-Item "$(Get-ChildItem "$p14\ffmpeg.new" -Directory | Select-Object -First 1)\*" "$p14\ffmpeg"
    Remove-Item "$p14\ffmpeg.new" -Recurse
}
if (-not (Test-Path "$p14\tools\venv\Lib\site-packages\clang\native\libclang.dll")) {
    # Only for building: reads FFmpeg's headers.
    uv venv "$p14\tools\venv"
    uv pip install --python "$p14\tools\venv\Scripts\python.exe" libclang==18.1.1
}
if (-not $NoBuild) {
    Push-Location "$root\experiments\frontend\rust"
    try { cargo build --release; if ($LASTEXITCODE) { throw 'The Rust window could not be built.' } } finally { Pop-Location }
}
$app = "$p14\studio"
New-Item -ItemType Directory -Force $app | Out-Null
Copy-Item "$p14\target\release\cleanframe-studio.exe" $app -Force
Copy-Item "$p14\ffmpeg\bin\*.dll" $app -Force
Copy-Item "$p14\ffmpeg\LICENSE.txt" "$app\FFMPEG-LICENSE.txt" -Force
"Ready: $app\cleanframe-studio.exe, $([math]::Round((Get-ChildItem $app | Measure-Object Length -Sum).Sum / 1MB)) MB with FFmpeg"
