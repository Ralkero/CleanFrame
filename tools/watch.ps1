# Shows the progress of tools/benchmark.py in its own window. Only reads the log.
param([string]$Log, [string]$Title = 'CleanFrame benchmark')
$Host.UI.RawUI.WindowTitle = $Title
Add-Type -Namespace W -Name C -MemberDefinition '[DllImport("kernel32.dll")] public static extern IntPtr GetStdHandle(int n); [DllImport("kernel32.dll")] public static extern bool GetConsoleMode(IntPtr h, out uint m); [DllImport("kernel32.dll")] public static extern bool SetConsoleMode(IntPtr h, uint m);'
$in = [W.C]::GetStdHandle(-10); $mode = 0
if ([W.C]::GetConsoleMode($in, [ref]$mode)) { [void][W.C]::SetConsoleMode($in, ($mode -band (-bnot 0x40)) -bor 0x80) }
$e = [char]27; $start = Get-Date
Write-Host "$e[2J$e[?25l"
while ($true) {
    $lines = if (Test-Path $Log) { @(Get-Content $Log -Tail 400) } else { @() }
    $step = $lines | Where-Object { $_ -match '^STEP (\d+)/(\d+) (.+)' } | Select-Object -Last 1
    $n = 0; $total = 1; $what = 'Starting'
    if ($step -match '^STEP (\d+)/(\d+) (.+)') { $n = [int]$Matches[1]; $total = [int]$Matches[2]; $what = $Matches[3] }
    $finished = [bool]($lines -match '^FINISHED'); $failed = [bool]($lines -match '^Traceback')
    $f = if ($finished) { 1 } else { [math]::Min(1, $n / $total) }
    $spent = (Get-Date) - $start
    $left = if ($f -gt 0.02 -and -not $finished) { [timespan]::FromSeconds($spent.TotalSeconds * (1 - $f) / $f).ToString('h\:mm\:ss') } else { '-' }
    $bar = ('█' * [int]($f * 50)).PadRight(50, '░')
    $recent = $lines | Where-Object { $_ -like '{*' } | Select-Object -Last 6 | ForEach-Object {
        $r = $_ | ConvertFrom-Json
        '  {0,-11}{1,-7}{2,-12}{3,-7}{4,8} fps  {5}' -f $r.kind, "$($r.size)$($r.clip)", "$($r.engine)$($r.encoder)", $r.run, $r.fps, $(if ($r.vram_gb) { "$($r.vram_gb) GB VRAM" }) }
    $out = @("  $Title", '', "  $bar $([math]::Round($f * 100))%", "  Step $n of $total   Elapsed $($spent.ToString('h\:mm\:ss'))   Time left $left (steps vary)", "  Now: $what", '') + $recent
    Write-Host ("$e[H" + (($out | ForEach-Object { "$_$e[K" }) -join "`n") + "$e[J") -NoNewline
    if ($finished -or $failed) { break }
    Start-Sleep 1
}
Write-Host "`n`n  $(if ($failed) { 'Stopped by an error. See the log.' } else { 'Finished.' }) Press Enter to close.$e[?25h"
[void][Console]::ReadLine()
