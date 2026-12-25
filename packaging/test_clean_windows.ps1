# Runs inside a bare Windows container, see .github/workflows/windows.yml. Installs CleanFrame there, downloads the AI
# engine for processors and a model through the app, and lets them work.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

function Assert($Good, [string]$Text) { if (-not $Good) { Write-Host "FAILED: $Text"; exit 1 } else { Write-Host "ok: $Text" } }
function Invoke-Worker { # Shows what it says and stops when it fails.
    Write-Host "> CleanFrameWorker $args"
    $ErrorActionPreference = 'Continue'
    & "$App\CleanFrameWorker.exe" @args 2>&1 | ForEach-Object { "$_" } | Select-Object -Last 40 | Out-Host
    if ($LASTEXITCODE) { Write-Host "FAILED with $LASTEXITCODE"; exit 1 }
}

Write-Host (Get-CimInstance Win32_OperatingSystem).Caption
foreach ($Name in 'python', 'git', 'uv', 'ffmpeg', 'pip') {
    Assert (-not (Get-Command $Name -ErrorAction SilentlyContinue)) "$Name is not here"
}
Assert (-not (Test-Path C:\Windows\System32\vcruntime140_threads.dll)) 'Visual C++ libraries are not installed'

$App = Join-Path $env:LOCALAPPDATA 'Programs\CleanFrame'
$Setup = Get-Item C:\dist\CleanFrame-Setup-*.exe
$Done = Start-Process $Setup.FullName '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CURRENTUSER /LOG=C:\setup.log' -Wait -PassThru
if ($Done.ExitCode) { Get-Content C:\setup.log -Tail 30 }
Assert ($Done.ExitCode -eq 0) 'setup finished'
Assert (Test-Path "$App\CleanFrame.exe") 'the app is where it should be'

Invoke-Worker --version
Invoke-Worker doctor
Invoke-Worker selftest

$Window = Start-Process "$App\CleanFrame.exe" -PassThru
Start-Sleep 15
Assert (-not $Window.HasExited) 'the window program keeps running'
Assert (@(Get-Process CleanFrameWorker -ErrorAction SilentlyContinue).Count -eq 1) 'it started one worker'
$Log = Get-Content -Raw "$env:USERPROFILE\.cleanframe\logs\app.log"
Assert ($Log -notmatch 'Traceback| ERROR ') "no errors in its log"
Stop-Process -Id $Window.Id
Start-Sleep 5
Assert (-not (Get-Process CleanFrameWorker -ErrorAction SilentlyContinue)) 'the worker ended with it'

Invoke-Worker engines install cpu
Invoke-Worker models install lama
Invoke-Worker models install sttn
Invoke-Worker selftest
Invoke-Worker engines verify cpu

$Uninstall = Get-Item "$App\unins*.exe"
Start-Process $Uninstall.FullName '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /COMPONENTS /DATA' -Wait
for ($n = 0; $n -lt 60 -and (Test-Path $App); $n++) { Start-Sleep 1 }
Assert (-not (Test-Path $App)) 'uninstalled'
Assert (-not (Test-Path "$env:USERPROFILE\.cleanframe\runtime")) 'the AI engine was removed when asked to'
Write-Host 'Everything works on a bare Windows.'
