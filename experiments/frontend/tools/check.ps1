# All tests of the prototypes, on a desktop that nobody sees. About two minutes.
#     pwsh experiments/frontend/tools/check.ps1 [-Build quick] [-NoAI]
param([string]$Build = 'release', [switch]$NoAI)
$root = (Resolve-Path "$PSScriptRoot\..\..\..").Path
$py = "$root\.venv\Scripts\python.exe"
$out = "$root\build\p14\out"
$env:PATH = "$root\build\p14\ffmpeg\bin;$env:PATH"
$env:PYTHONUTF8 = '1'
if (-not (Test-Path "$root\build\p14\media\1080p24.mp4")) { & $py "$root\experiments\frontend\tools\footage.py" --out "$root\build\p14\media" }
Push-Location "$root\experiments\frontend\rust"
cargo test --profile $Build --test reference --test picture
$bad = [int]($LASTEXITCODE -ne 0)
Pop-Location
# Those without the AI at the same time, those that share the graphics card one after another.
$jobs = foreach ($name in 'first', 'look', 'timeline', 'viewport') {
    Start-ThreadJob -Name $name -ArgumentList $name {
        param($name)
        & $using:py "$using:root\experiments\frontend\tools\drive.py" "$using:root\experiments\frontend\scripts\$name.json" "$using:out\$name" --profile $using:Build --no-ai 2>&1
        "exit $LASTEXITCODE"
    }
}
$jobs += Start-ThreadJob -Name 'quick' { & $using:py "$using:root\tools\hidden_desktop.py" $using:py "$using:root\experiments\frontend\tools\quick.py" "$using:out\quick" 2>&1; "exit $LASTEXITCODE" }
$results = @{}
foreach ($job in $jobs) { $results[$job.Name] = $job | Receive-Job -Wait }
if (-not $NoAI) {
    foreach ($name in 'engine-opencv', 'engine-propainter', 'crash') {
        $results[$name] = (& $py "$root\experiments\frontend\tools\drive.py" "$root\experiments\frontend\scripts\$name.json" "$out\$name" --profile $Build 2>&1) + "exit $LASTEXITCODE"
    }
    $results['quick with AI'] = (& $py "$root\tools\hidden_desktop.py" $py "$root\experiments\frontend\tools\quick.py" "$out\quick-ai" --ai 2>&1) + "exit $LASTEXITCODE"
}
foreach ($name in $results.Keys | Sort-Object) {
    $lines = $results[$name] | ForEach-Object { "$_" }
    $wrong = @($lines | Where-Object { $_ -match '^(WRONG|GAVE UP|unknown step|Traceback)' })
    # Without its last line, something ended it halfway, and what was not checked does not count as right.
    $ended = $lines[-1] -eq 'exit 0' -and @($lines | Where-Object { $_ -match '^(script finished|problems:)' }).Count -gt 0
    '{0,-18} {1,3} ok  {2} wrong{3}' -f $name, @($lines | Where-Object { $_ -match '^ok ' }).Count, $wrong.Count, $(if (-not $ended) { "  NOT FINISHED, $($lines[-1])" })
    $wrong | ForEach-Object { "    $_" }
    $bad += $wrong.Count + [int](-not $ended)
}
exit [int]($bad -gt 0)
