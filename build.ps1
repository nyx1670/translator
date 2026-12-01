# Builds dist\Translator\Translator.exe (run inside the venv: .venv\Scripts\Activate.ps1)
$ErrorActionPreference = "Stop"
python tools/make_icon.py
python -m PyInstaller --noconfirm --clean translator.spec
Write-Host "Built: $PWD\dist\Translator\Translator.exe"
