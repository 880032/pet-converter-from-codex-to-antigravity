param(
    [string]$Python,
    [string]$WorkDirectory = (Join-Path $PSScriptRoot '.build'),
    [string]$OutputDirectory = (Join-Path $PSScriptRoot 'dist')
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'scripts\bootstrap.ps1')
$name = 'Pet Converter from Codex to Antigravity'
$version = (Get-Content -LiteralPath (Join-Path $PSScriptRoot 'VERSION') -Raw).Trim()
if ($version -notmatch '^v[0-9]+\.[0-9]+\.[0-9]+$') { throw 'Invalid VERSION.' }
$work = [IO.Path]::GetFullPath($WorkDirectory)
$out = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Force -Path $out | Out-Null
$venvPython = Initialize-ConverterEnvironment $PSScriptRoot $work $Python 'requirements-build.txt'
$staging = Join-Path $work 'freeze'
New-Item -ItemType Directory -Force -Path $staging | Out-Null
$dist = Join-Path $staging 'dist'
$assets = Join-Path $PSScriptRoot 'assets'
Push-Location -LiteralPath $PSScriptRoot
try {
    Invoke-Checked $venvPython @('-B', '-m', 'PyInstaller', '--noconfirm', '--windowed', '--onedir',
        '--noupx', '--name', $name, '--icon', (Join-Path $assets 'converter.ico'),
        '--add-data', "$assets;assets",
        '--distpath', $dist, '--workpath', (Join-Path $staging 'build'), '--specpath', $staging,
        (Join-Path $PSScriptRoot 'Launch.pyw'))
    $bundle = Join-Path $dist $name
    foreach ($file in @('install.ps1', 'README.md', 'README.ja.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'VERSION')) {
        Copy-Item -LiteralPath $file -Destination $bundle
    }
    $docs = New-Item -ItemType Directory -Path (Join-Path $bundle 'docs')
    Copy-Item -LiteralPath 'docs/screenshot.png' -Destination $docs.FullName
    $notices = New-Item -ItemType Directory -Path (Join-Path $bundle 'licenses')
    Invoke-Checked $venvPython @('-B', 'scripts/collect_licenses.py', $notices.FullName)
    $archive = Join-Path $out "Pet-Converter-from-Codex-to-Antigravity-$version-windows-x64.zip"
    Invoke-Checked $venvPython @('-B', '-m', 'zipfile', '-c', $archive, $bundle)
    $checksum = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
    "$checksum  $([IO.Path]::GetFileName($archive))" | Set-Content -LiteralPath "$archive.sha256" -Encoding Ascii
    Write-Output $archive
    Write-Output "$archive.sha256"
} finally {
    Pop-Location
}
