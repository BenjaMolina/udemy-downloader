# Download the external binaries the bundled DRM sidecar needs into sidecar-bin/.
#
# The Electron app (Udeler-Reborn) bundles these next to the PyInstaller engine so
# end users do not need ffmpeg/aria2c/yt-dlp installed. They are git-ignored
# (*.exe); this script reproduces them on any Windows machine with PowerShell 5.1.
#
# Versions are pinned for reproducibility. To bump a version, update the URL and
# the expected SHA256 in $ExpectedHashes (run the script once and compare, or use
# Get-FileHash on the extracted binary).
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\fetch-sidecar-bin.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\fetch-sidecar-bin.ps1 -Force
[CmdletBinding()]
param(
  [string]$BinDir,
  [switch]$Force
)

$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not $BinDir) { $BinDir = Join-Path $repoRoot 'sidecar-bin' }
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

$FfmpegUrl = 'https://github.com/GyanD/codexffmpeg/releases/download/9.0.2/ffmpeg-9.0.2-essentials_build.zip'
$Aria2Url = 'https://github.com/aria2/aria2/releases/download/release-1.37.0/aria2-1.37.0-win-64bit-build1.zip'
$YtDlpUrl = 'https://github.com/yt-dlp/yt-dlp/releases/download/2026.12.06/yt-dlp.exe'

$ExpectedHashes = @{
  'ffmpeg.exe'  = '3256173f3f8bffd7df12227c68adf68025edb1832273a9530688a7bb1ed8edec'
  'ffprobe.exe' = 'f0d36ecbbdd3bcfac3efa078c96c7271c2e68b3810595552ac3b7f17e9a65c52'
  'aria2c.exe'  = 'be2099c214f63a3cb4954b09a0becd6e2e34660b886d4c898d260febfe9d70c2'
  'yt-dlp.exe'  = 'ac8abef21e2c2a6a341cff7969b05497aad40390b22beb5ab1bd1cdcf8792df5'
}

$Required = @('ffmpeg.exe', 'ffprobe.exe', 'aria2c.exe', 'yt-dlp.exe')

if (-not $Force) {
  $present = $true
  foreach ($name in $Required) {
    if (-not (Test-Path (Join-Path $BinDir $name))) { $present = $false; break }
  }
  if ($present) {
    Write-Host "Binaries already present in $BinDir (use -Force to refresh)."
    exit 0
  }
}

function Get-RemoteFile {
  param([string]$Url, [string]$Destination)
  Write-Host "  downloading $Url"
  $client = New-Object System.Net.WebClient
  try {
    $client.DownloadFile($Url, $Destination)
  } finally {
    $client.Dispose()
  }
}

function Assert-Sha256 {
  param([string]$Path)
  $name = Split-Path -Leaf $Path
  $expected = $ExpectedHashes[$name]
  if (-not $expected) { return }
  $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash.ToLowerInvariant()
  if ($actual -ne $expected.ToLowerInvariant()) {
    throw "SHA256 mismatch for $name`n  expected: $expected`n  actual:   $actual"
  }
  Write-Host "  hash OK: $name"
}

$tmp = Join-Path ([IO.Path]::GetTempPath()) ('udeler-sidecar-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
try {
  # ffmpeg + ffprobe
  $ffmpegZip = Join-Path $tmp 'ffmpeg.zip'
  Get-RemoteFile $FfmpegUrl $ffmpegZip
  $ffmpegExtract = Join-Path $tmp 'ffmpeg'
  Expand-Archive -LiteralPath $ffmpegZip -DestinationPath $ffmpegExtract -Force
  foreach ($name in @('ffmpeg.exe', 'ffprobe.exe')) {
    $found = Get-ChildItem $ffmpegExtract -Recurse -Filter $name | Select-Object -First 1
    if (-not $found) { throw "Could not find $name in the ffmpeg archive." }
    Copy-Item $found.FullName (Join-Path $BinDir $name) -Force
  }

  # aria2
  $aria2Zip = Join-Path $tmp 'aria2.zip'
  Get-RemoteFile $Aria2Url $aria2Zip
  $aria2Extract = Join-Path $tmp 'aria2'
  Expand-Archive -LiteralPath $aria2Zip -DestinationPath $aria2Extract -Force
  $aria2c = Get-ChildItem $aria2Extract -Recurse -Filter 'aria2c.exe' | Select-Object -First 1
  if (-not $aria2c) { throw 'Could not find aria2c.exe in the aria2 archive.' }
  Copy-Item $aria2c.FullName (Join-Path $BinDir 'aria2c.exe') -Force

  # yt-dlp (official self-contained release; the pip .exe is only a stub)
  Get-RemoteFile $YtDlpUrl (Join-Path $BinDir 'yt-dlp.exe')
} finally {
  Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}

Write-Host 'Verifying binaries...'
foreach ($name in $Required) {
  $path = Join-Path $BinDir $name
  if (-not (Test-Path $path)) { throw "Missing binary: $path" }
  Assert-Sha256 $path
}

Get-ChildItem $BinDir | Sort-Object Name |
  Select-Object Name, @{ n = 'MB'; e = { [math]::Round($_.Length / 1MB, 1) } } |
  Format-Table -AutoSize | Out-String | Write-Host

Write-Host "Binaries ready in $BinDir"
