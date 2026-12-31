# Whether tools\try.cmd starts Snipux, stops it, and leaves an installed one's
# settings and shortcuts alone. For windows-trial.yml: it writes a pretend
# config.json where the installed Snipux has its own.
$ErrorActionPreference = "Stop"
$installed = "$env:USERPROFILE\.config\snipux"
$menu = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs"
New-Item -ItemType Directory -Force $installed | Out-Null
Set-Content "$installed\config.json" '{"setup_complete": true}' -NoNewline

function Running {
    @(Get-CimInstance Win32_Process | Where-Object {
        $_.Name -like "python*" -and $_.CommandLine -like "*snipux*" })
}

cmd /c tools\try.cmd
if ($LASTEXITCODE) { throw "try.cmd failed" }
Start-Sleep 12
Running | ForEach-Object { "running: $($_.CommandLine)" }
if (-not (Running)) { throw "it did not start" }

cmd /c tools\try.cmd stop
Start-Sleep 5
Running | ForEach-Object { "left: $($_.CommandLine)" }
if (Running) { throw "something is still running" }

$log = "$env:USERPROFILE\.config\snipux-trial\snipux.log"
if (Test-Path $log) { Get-Content $log }
Get-ChildItem "$env:USERPROFILE\.config\snipux-trial" -Recurse | ForEach-Object FullName
if (@(Get-ChildItem $installed).Count -ne 1) { throw "the installed settings were written to" }
if ((Get-Content "$installed\config.json" -Raw) -ne '{"setup_complete": true}') { throw "config.json changed" }
$links = @(Get-ChildItem $menu -Recurse -Filter "*nipux*.lnk")
if ($links) { throw "shortcuts were written: $links" }
"all as it was"
