[CmdletBinding()]
param(
    [string]$Python = "python",
    [string]$BuildDirectory = (Join-Path $PSScriptRoot ".build"),
    [string]$OutputDirectory = (Join-Path $PSScriptRoot "dist")
)
$ErrorActionPreference = "Stop"
& $Python -m venv (Join-Path $BuildDirectory "venv")
if ($LASTEXITCODE) { throw "Python environment creation failed." }
$BuildPython = Join-Path $BuildDirectory "venv/Scripts/python.exe"
& $BuildPython -m pip install -r (Join-Path $PSScriptRoot "requirements-build.txt")
if ($LASTEXITCODE) { throw "Dependency installation failed." }
& $BuildPython -m PyInstaller --noconfirm --distpath $OutputDirectory --workpath (Join-Path $BuildDirectory "pyinstaller") (Join-Path $PSScriptRoot "Pulse.spec")
if ($LASTEXITCODE) { throw "Windows build failed." }
