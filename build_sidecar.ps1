# Build the standalone DRM sidecar executable for Udeler-Reborn.
#
# Produces an "onedir" bundle at dist\drm_sidecar\ with drm_sidecar.exe and the
# bundled Python runtime + libraries (including curl_cffi's native libcurl and
# pywidevine). ffmpeg/ffprobe and the yt-dlp CLI binary are NOT bundled here;
# the Electron app ships them via extraResources (see Udeler-Reborn).
param(
    [switch]$Clean,
    [switch]$SkipInstall
)

$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$venv = Join-Path $root '.venv'
$py = Join-Path $venv 'Scripts\python.exe'

if (-not (Test-Path $py)) {
    Write-Host 'Creating virtual environment (.venv)...'
    python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'venv creation failed' }
}

if (-not $SkipInstall) {
    Write-Host 'Installing dependencies + PyInstaller...'
    & $py -m pip install --upgrade pip
    & $py -m pip install -r (Join-Path $root 'requirements.txt') pyinstaller
    if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }
}

$cleanArg = @()
if ($Clean) { $cleanArg = @('--clean') }

Write-Host 'Building drm_sidecar (onedir)...'
& $py -m PyInstaller --noconfirm @cleanArg `
    --onedir `
    --name drm_sidecar `
    --paths $root `
    --collect-all curl_cffi `
    --collect-all pywidevine `
    --collect-data demoji `
    --collect-submodules yt_dlp `
    --collect-submodules browser_cookie3 `
    (Join-Path $root 'sidecar_cli.py')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed' }

$exe = Join-Path $root 'dist\drm_sidecar\drm_sidecar.exe'
Write-Host "Built: $exe"
