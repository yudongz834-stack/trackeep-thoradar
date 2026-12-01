# Orchestrator: is another headless probe browser running for another seat?  Prints one number only (never a command line).
# A probe browser's main process carries --remote-debugging-port and --user-data-dir; its profile path names the seat's folder.
param([string[]]$Markers = @('bld-scratch', 'T1130-radar-bld', 'T1130-radar-rev', 'T1130-I18N-BUILD', 'ux-probe', 'blip-look', 'radar-shots'))
$n = 0
Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" | ForEach-Object {
    $c = [string]$_.CommandLine
    if ($c.Contains('remote-debugging-port') -and $c.Contains('user-data-dir')) {
        foreach ($m in $Markers) { if ($c.Contains($m)) { $n++; break } }
    }
}
Write-Output $n
