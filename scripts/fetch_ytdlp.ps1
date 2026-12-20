# Downloads yt-dlp.exe (trailers: mpv plays YouTube links through it) from the latest
# yt-dlp/yt-dlp release into vendor/, checked against the release's SHA2-256SUMS.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\fetch_ytdlp.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$vendor = Join-Path $root 'vendor'
New-Item -ItemType Directory -Force $vendor | Out-Null

$base = 'https://github.com/yt-dlp/yt-dlp/releases/latest/download'
$work = Join-Path ([IO.Path]::GetTempPath()) ("yt-dlp-" + [guid]::NewGuid())
New-Item -ItemType Directory $work | Out-Null
try {
    $exe = Join-Path $work 'yt-dlp.exe'
    $sums = Join-Path $work 'SHA2-256SUMS'
    Invoke-WebRequest "$base/yt-dlp.exe" -OutFile $exe -UseBasicParsing
    Invoke-WebRequest "$base/SHA2-256SUMS" -OutFile $sums -UseBasicParsing
    $line = Get-Content $sums | Where-Object { $_ -match '\syt-dlp\.exe$' } | Select-Object -First 1
    if (-not $line) { throw 'yt-dlp.exe not listed in SHA2-256SUMS' }
    $expected = ($line -split '\s+')[0].ToLower()
    $actual = (Get-FileHash $exe -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $expected) { throw "SHA-256 mismatch: $actual, expected $expected" }
    Copy-Item $exe (Join-Path $vendor 'yt-dlp.exe') -Force
    Write-Host "OK: $(Join-Path $vendor 'yt-dlp.exe') (SHA-256 $actual)"
} finally {
    Remove-Item -Recurse -Force $work
}
