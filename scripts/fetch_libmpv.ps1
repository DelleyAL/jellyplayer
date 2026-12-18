# Downloads libmpv-2.dll from the latest shinchiro/mpv-winbuild-cmake release into vendor/.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\fetch_libmpv.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$vendor = Join-Path $root 'vendor'
New-Item -ItemType Directory -Force $vendor | Out-Null

$repo = 'https://github.com/shinchiro/mpv-winbuild-cmake'
# The REST API is rate-limited for anonymous clients: resolve the latest tag through the
# /releases/latest redirect and read the asset list from the expanded_assets fragment instead.
$latest = Invoke-WebRequest "$repo/releases/latest" -UseBasicParsing -MaximumRedirection 5
$tag = ($latest.BaseResponse.ResponseUri.AbsoluteUri -split '/')[-1]
$assets = Invoke-WebRequest "$repo/releases/expanded_assets/$tag" -UseBasicParsing
$match = [regex]::Match($assets.Content, 'mpv-dev-x86_64-v3-[\w.-]+?\.7z')
if (-not $match.Success) { throw "mpv-dev-x86_64-v3-*.7z not found in release $tag" }
$asset = [pscustomobject]@{
    name                 = $match.Value
    browser_download_url = "$repo/releases/download/$tag/$($match.Value)"
}
Write-Host "Release ${tag}: $($asset.name)"

$work = Join-Path ([IO.Path]::GetTempPath()) ("libmpv-" + [guid]::NewGuid())
New-Item -ItemType Directory $work | Out-Null
try {
    $archive = Join-Path $work $asset.name
    Invoke-WebRequest $asset.browser_download_url -OutFile $archive -UseBasicParsing
    $out = Join-Path $work 'out'
    New-Item -ItemType Directory $out | Out-Null
    & tar.exe -xf $archive -C $out libmpv-2.dll
    if ($LASTEXITCODE -ne 0) { throw "tar failed ($LASTEXITCODE)" }
    Copy-Item (Join-Path $out 'libmpv-2.dll') (Join-Path $vendor 'libmpv-2.dll') -Force
    Write-Host "OK: $(Join-Path $vendor 'libmpv-2.dll')"
} finally {
    Remove-Item -Recurse -Force $work
}
