# Build dist\JellyPlayer\JellyPlayer.exe and put a JellyPlayer shortcut on the Desktop.
# Usage (from the project folder):  powershell -ExecutionPolicy Bypass -File scripts\build.ps1
#   -NoShortcut : build only
param([switch]$NoShortcut)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path "vendor\libmpv-2.dll")) {
    Write-Host "libmpv-2.dll absent : téléchargement..."
    & "$root\scripts\fetch_libmpv.ps1"
}
if (-not (Test-Path "vendor\yt-dlp.exe")) {
    Write-Host "yt-dlp.exe absent : téléchargement..."
    & "$root\scripts\fetch_ytdlp.ps1"
}

# The build number, only for this build: from the sources there is none.
$number = Join-Path $root "jellyplayer\_build.py"
"BUILD = $(git rev-list --count HEAD)" | Out-File -Encoding ascii $number
try {
    & "$root\.venv\Scripts\pyinstaller.exe" --noconfirm --clean JellyPlayer.spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller a échoué ($LASTEXITCODE)" }
} finally {
    Remove-Item $number
}

$exe = Join-Path $root "dist\JellyPlayer\JellyPlayer.exe"
if (-not (Test-Path $exe)) { throw "Introuvable : $exe" }
Write-Host "Construit : $exe"

if (-not $NoShortcut) {
    $desktop = [Environment]::GetFolderPath("Desktop")  # follows OneDrive redirection
    $link = Join-Path $desktop "JellyPlayer.lnk"
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($link)
    $shortcut.TargetPath = $exe
    $shortcut.WorkingDirectory = Split-Path -Parent $exe
    $shortcut.IconLocation = "$exe,0"
    $shortcut.Description = "JellyPlayer : lecteur Jellyfin (Direct Play)"
    $shortcut.Save()
    Write-Host "Raccourci : $link"
}
