# Builds build\Piquet-Setup.exe on Windows with Inno Setup 6 (free: https://jrsoftware.org/isdl.php, or
# winget install -e --id JRSoftware.InnoSetup). The repository the installer fetches Piquet from defaults to Piquet's
# public one, so a build made from any copy fetches the public code:
#   powershell -ExecutionPolicy Bypass -File tools\windows\build-installer.ps1 [repository URL]
param([string]$Repo = "")
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Repo) { $Repo = "https://github.com/WhoSurveils/PIQUET.git" }
if (-not ($Repo -match '^(https?://|git@|ssh://)')) { throw "Give the repository's address: build-installer.ps1 https://github.com/you/piquet.git" }
$iscc = (Get-Command iscc -ErrorAction SilentlyContinue).Source
if (-not $iscc) {
  foreach ($p in @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe")) {
    if (Test-Path $p) { $iscc = $p; break }
  }
}
if (-not $iscc) { throw "Inno Setup 6 is not here: winget install -e --id JRSoftware.InnoSetup, then run this again." }
& $iscc "/DRepo=$Repo" (Join-Path $here "piquet.iss")
if ($LASTEXITCODE -ne 0) { throw "The installer was not built." }
Write-Host "Made build\Piquet-Setup.exe (repository $Repo)"
