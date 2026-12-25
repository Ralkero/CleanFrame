# Starts both prototypes as a double click does, looks for their windows and closes them.
#     python tools/hidden_desktop.py pwsh -NoProfile -File experiments/frontend/tools/starters.ps1 VIDEO
param([string]$Video)
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$env:QT_D3D_NO_VBLANK_THREAD = '1'  # Only this invisible desktop needs it.
$A = [System.Windows.Automation.AutomationElement]
$all = [System.Windows.Automation.Condition]::TrueCondition
$bad = 0
if (Get-Process cleanframe-studio -ErrorAction SilentlyContinue) { "Another prototype window is open. Close it first, or this would close the wrong one."; exit 1 }
Set-Location $env:TEMP
foreach ($file in Get-ChildItem "$PSScriptRoot\..\Start CleanFrame*.cmd") {
    $title = if ($file.Name -match 'Rust') { 'CleanFrame Studio (prototype)' } else { 'CleanFrame Quick (prototype)' }
    Start-Process $file.FullName "`"$Video`"" -WindowStyle Hidden  # As Explorer does: nobody waits for its output.
    $w = $null
    foreach ($n in 1..80) {
        Start-Sleep -Milliseconds 250
        $w = $A::RootElement.FindAll('Children', $all) | Where-Object { $_.Current.Name -like "*$title*" } | Select-Object -First 1
        if ($w) { break }
    }
    if (-not $w) { "WRONG $($file.Name): no window"; $bad++; continue }
    $id = $w.Current.ProcessId
    Start-Sleep 12
    $engine = @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$id" | Where-Object Name -match 'python').Count
    $text = @($w.FindAll('Descendants', $all) | ForEach-Object { $_.Current.Name }) -match 'Radeon|1080p24'
    $w.GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close()
    $ended = $false
    foreach ($n in 1..60) { Start-Sleep -Milliseconds 250; if (-not (Get-Process -Id $id -ErrorAction SilentlyContinue)) { $ended = $true; break } }
    "$(if ($ended) { 'ok   ' } else { 'WRONG'; }) $($file.Name): window, $engine helper programs, sees: $($text -join ', '). Ended after closing: $ended"
    if (-not $ended) { $bad++; Stop-Process -Id $id -Force }
}
exit $bad
