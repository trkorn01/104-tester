# 104 Tester yayın derlemesi: testler -> simge -> exe (PyInstaller) -> kurulum (Inno Setup)
# Kullanım (proje kökünde):  powershell -ExecutionPolicy Bypass -File packaging\build.ps1
param([switch]$SkipTests)
$ErrorActionPreference = "Stop"
$env:PYTHONIOENCODING = "utf-8"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }

$version = (Select-String -Path "tester104\__init__.py" -Pattern '__version__ = "([^"]+)"').Matches[0].Groups[1].Value
Write-Host "== 104 Tester $version derleniyor"

& $py -m pip install -q -r requirements.txt pyinstaller pytest pytest-asyncio httpx
if ($LASTEXITCODE) { throw "pip başarısız" }

if (-not $SkipTests) {
  & $py -m pytest -q
  if ($LASTEXITCODE) { throw "Testler başarısız" }
}

& $py packaging\make_icon.py
if ($LASTEXITCODE) { throw "Simge üretilemedi" }

& $py -m PyInstaller packaging\tester104.spec --noconfirm --clean --distpath dist --workpath build
if ($LASTEXITCODE) { throw "PyInstaller başarısız" }

$iscc = @(
  "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
  "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
  "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 bulunamadı (winget install JRSoftware.InnoSetup)" }

& $iscc "/DAppVersion=$version" packaging\installer.iss
if ($LASTEXITCODE) { throw "Inno Setup başarısız" }

$zip = "dist\104Tester-$version-portable.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path "dist\104Tester\*" -DestinationPath $zip
Get-ChildItem dist -File | ForEach-Object { "{0,-40} {1,8:N1} MB" -f $_.Name, ($_.Length / 1MB) }
