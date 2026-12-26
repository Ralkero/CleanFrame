# What a screen reader finds in both prototypes, read through Windows' UI Automation.
#     python tools/hidden_desktop.py pwsh -NoProfile -File experiments/frontend/tools/names.ps1
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$root = (Resolve-Path "$PSScriptRoot\..\..\..").Path
$env:PATH = "$root\build\p14\ffmpeg\bin;$env:PATH"
$env:CLEANFRAME_KEEP_OUT = "$([Environment]::GetFolderPath('UserProfile'))\.cleanframe"
$env:CLEANFRAME_HOME = "$root\local\home"; $env:CLEANFRAME_RESULTS = "$root\build\p14\out\names\results"; $env:CLEANFRAME_TEMP = "$root\build\p14\out\names\temp"
$env:QT_D3D_NO_VBLANK_THREAD = '1'; $env:QSG_RENDER_LOOP = 'basic'
New-Item -ItemType Directory -Force $env:CLEANFRAME_RESULTS, $env:CLEANFRAME_TEMP | Out-Null
$video = "$root\build\p14\media\1080p24.mp4"
$A = [System.Windows.Automation.AutomationElement]
$bad = 0
foreach ($which in 'Rust', 'Quick') {
    $p = if ($which -eq 'Rust') { Start-Process "$root\build\p14\target\release\cleanframe-studio.exe" "--no-ai --data `"$root\build\p14\out\names\rust`" `"$video`"" -PassThru }
    else { Start-Process "$root\.venv\Scripts\pythonw.exe" "`"$root\experiments\frontend\quick\main.py`" --no-ai `"$video`"" -PassThru }
    $w = $null
    foreach ($n in 1..60) {
        Start-Sleep -Milliseconds 250
        $ids = @($p.Id) + @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($p.Id)" | ForEach-Object ProcessId)
        $w = $A::RootElement.FindAll('Children', [System.Windows.Automation.Condition]::TrueCondition) | Where-Object { $ids -contains $_.Current.ProcessId -and $_.Current.Name -and $_.Current.ClassName -ne "ConsoleWindowClass" } | Select-Object -First 1
        if ($w) { break }
    }
    if (-not $w) { "${which}: no window. Ended: $($p.HasExited) $($p.ExitCode)"; $A::RootElement.FindAll("Children", [System.Windows.Automation.Condition]::TrueCondition) | ForEach-Object { "   seen: $($_.Current.Name) $($_.Current.ClassName) $($_.Current.ProcessId)" }; $bad++; continue }
    Start-Sleep 3
    $null = $w.FindAll('Descendants', [System.Windows.Automation.Condition]::TrueCondition)  # The first question switches the support on.
    Start-Sleep 1
    $all = @($w.FindAll('Descendants', [System.Windows.Automation.Condition]::TrueCondition) | ForEach-Object Current)
    $use = @($all | Where-Object { $_.ControlType.ProgrammaticName -match 'Button|CheckBox|Slider|Edit|ComboBox|TabItem|Spinner|RadioButton|MenuItem|ListItem' })
    $none = @($use | Where-Object { -not $_.Name -and $_.BoundingRectangle.Width -gt 0 })
    '{0}: window "{1}", {2} elements, {3} controls, {4} without a name, {5} reachable by keyboard' -f $which, $w.Current.Name, $all.Count, $use.Count, $none.Count, @($use | Where-Object IsKeyboardFocusable).Count
    $none | Select-Object -First 12 | ForEach-Object { "   without: $($_.ControlType.ProgrammaticName) at $($_.BoundingRectangle)" }
    $use | Group-Object { $_.ControlType.ProgrammaticName } | ForEach-Object { "   $($_.Count) $($_.Name): $((@($_.Group.Name) | Select-Object -First 6) -join ' | ')" }
    $bad += $none.Count
    foreach ($id in $ids) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
}
exit [int]($bad -gt 0)
