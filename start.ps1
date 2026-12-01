# PowerShell launcher for Windows 11 Remote File Server
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Set-Location $PSScriptRoot

Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host "  Starting Windows 11 Remote File & Media Access Platform" -ForegroundColor Cyan
Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host ""

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "Python was not found in your PATH. Please install Python 3.10+ from python.org"
    exit 1
}

Write-Host "Checking dependencies..." -ForegroundColor Gray
python -m pip install -q -r requirements.txt

Write-Host "Launching server..." -ForegroundColor Green
python run.py
