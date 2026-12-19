# Sets Piquet up on Windows 10/11, for the installer (piquet.iss) or on its own:
#   powershell -ExecutionPolicy Bypass -File setup-piquet.ps1 -Repo https://github.com/you/piquet.git
# Python 3.12 and Git come from winget when they are missing; Piquet is cloned into %LOCALAPPDATA%\Piquet\watch
# (or -Dir) and updates there as any git copy does; pywebview and pystray give it its window and tray icon; a Piquet
# shortcut goes in the Start menu and on the desktop. -Remove takes the shortcuts and the sign-in entry out, and
# leaves Piquet's folder and data where they are.
param(
  [string]$Repo = "",
  [string]$Dir = "$env:LOCALAPPDATA\Piquet\watch",
  [string]$Icon = "",
  [switch]$Remove
)
$ErrorActionPreference = "Stop"
$links = @(
  (Join-Path ([Environment]::GetFolderPath("Programs")) "Piquet.lnk"),
  (Join-Path ([Environment]::GetFolderPath("Desktop")) "Piquet.lnk")
)
$startup = Join-Path ([Environment]::GetFolderPath("Startup")) "piquet-app.vbs"

if ($Remove) {
  foreach ($l in $links + $startup) { if (Test-Path $l) { Remove-Item $l -Force } }
  Write-Host "Piquet's shortcuts are gone. Its folder and data are still in $Dir."
  exit 0
}

function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
function Need($id, $what) {
  if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    throw "$what is missing and winget is not here to get it. Install $what, then run Piquet's installer again."
  }
  Write-Host "Getting $what..."
  winget install -e --id $id --accept-source-agreements --accept-package-agreements | Out-Host
  Refresh-Path
}
function Find-Python {
  foreach ($c in @(@("py", "-3"), @("python"))) {
    $exe = $c[0]; $rest = @($c | Select-Object -Skip 1)
    if (Get-Command $exe -ErrorAction SilentlyContinue) {
      $v = & $exe @rest -c "import sys; print('%d.%d' % sys.version_info[:2]); print(sys.executable)" 2>$null
      if ($LASTEXITCODE -eq 0 -and $v) {
        $ver = [version]$v[0]
        if ($ver -ge [version]"3.10") { return $v[1] }
      }
    }
  }
  return $null
}

$py = Find-Python
if (-not $py) { Need "Python.Python.3.12" "Python 3.12"; $py = Find-Python }
if (-not $py) { throw "Python 3.10 or newer could not be found after installing it. Sign out and in, then run the installer again." }
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Need "Git.Git" "Git" }

if (-not (Test-Path (Join-Path $Dir "intel.py"))) {
  if (-not $Repo) { throw "No repository to fetch Piquet from." }
  New-Item -ItemType Directory -Force -Path (Split-Path $Dir) | Out-Null
  Write-Host "Getting Piquet from $Repo..."
  git clone $Repo $Dir | Out-Host
  if ($LASTEXITCODE -ne 0) { throw "Piquet could not be fetched from $Repo." }
}

Write-Host "Getting the window and tray icon (pywebview, pystray) and world time zones..."
& $py -m pip install --user --upgrade pywebview pystray tzdata | Out-Host
if ($LASTEXITCODE -ne 0) { Write-Warning "pywebview or pystray did not install: Piquet opens in the browser instead." }

$pyw = Join-Path (Split-Path $py) "pythonw.exe"
if (-not (Test-Path $pyw)) { $pyw = $py }
if (-not $Icon) { $Icon = Join-Path $Dir "tools\windows\piquet.ico" }
$sh = New-Object -ComObject WScript.Shell
foreach ($l in $links) {
  $s = $sh.CreateShortcut($l)
  $s.TargetPath = $pyw
  $s.Arguments = "`"$Dir\intel.py`" app"
  $s.WorkingDirectory = $Dir
  $s.Description = "Piquet in its own window"
  if (Test-Path $Icon) { $s.IconLocation = $Icon }
  $s.Save()
}
Write-Host "Piquet is set up. Open it from the Start menu or the desktop."
