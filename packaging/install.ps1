# Installs or updates Snipux on Windows for the current user, from one line:
#
#   irm https://raw.githubusercontent.com/CydoEntis/snipux/main/packaging/install.ps1 | iex
#
# Downloads the newest release's installer and runs it. No Python and no
# administrator rights, and Snipux updates itself from then on.

$ErrorActionPreference = 'Stop'
# The progress bar makes Windows PowerShell's download many times slower.
$ProgressPreference = 'SilentlyContinue'

function Say($text)  { Write-Host $text }
function Step($text) { Write-Host "==> $text" -ForegroundColor Green }
# `throw`, not `exit`: this script is meant to be run as
# `irm ... | iex`, and `exit` there ends the *session* -- closing the window
# the user is reading the error in.
function Fail($text) { Write-Host "error: $text" -ForegroundColor Red; throw 'Snipux was not installed.' }

if ($env:OS -ne 'Windows_NT') {
    Fail 'this installer is for Windows. On Linux use packaging/install.sh.'
}

# Windows PowerShell 5.1 does not offer TLS 1.2 by itself, and GitHub
# accepts nothing older.
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

Step 'Finding the newest Snipux...'
$release = Invoke-RestMethod 'https://api.github.com/repos/CydoEntis/snipux/releases/latest'
$asset = $release.assets | Where-Object { $_.name -like 'snipux-setup-*.exe' } | Select-Object -First 1
if (-not $asset) { Fail 'the newest release has no installer yet. Try again in a few minutes.' }

Step "Downloading $($asset.name)..."
$installer = Join-Path $env:TEMP $asset.name
Invoke-WebRequest $asset.browser_download_url -OutFile $installer -UseBasicParsing

# A copy pip installed would keep the hotkey and answer it instead.
Get-CimInstance Win32_Process | Where-Object {
    ($_.Name -in 'snipux.exe', 'snipuxw.exe') -or
    (($_.Name -in 'python.exe', 'pythonw.exe') -and $_.CommandLine -like '*snipux*')
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

Step 'Installing...'
# Not `-Wait`: that waits for Snipux too, which the installer starts and which
# runs until Quit.
$process = Start-Process -FilePath $installer -ArgumentList '/SILENT' -PassThru
$process.WaitForExit()
if ($process.ExitCode -ne 0) {
    Fail "the installer failed. Download snipux.exe from $($release.html_url) and run it instead."
}
Remove-Item -LiteralPath $installer -ErrorAction SilentlyContinue

Say ''
Say 'Done. Press Ctrl+Alt+S to take a snip.'
Say 'Installed Snipux with pip before? Remove that copy: py -m pip uninstall snipux'
