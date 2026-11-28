param(
    [string]$Python,
    [string]$WorkDirectory = (Join-Path $PSScriptRoot '.build'),
    [string]$DesktopDirectory = [Environment]::GetFolderPath('DesktopDirectory')
)

$ErrorActionPreference = 'Stop'
$name = 'Pet Converter from Codex to Antigravity'
$target = Join-Path $PSScriptRoot "$name.exe"
$arguments = ''
$icon = "$target,0"
if (-not (Test-Path -LiteralPath $target -PathType Leaf)) {
    . (Join-Path $PSScriptRoot 'scripts\bootstrap.ps1')
    $venvPython = Initialize-ConverterEnvironment $PSScriptRoot $WorkDirectory $Python 'requirements.txt'
    $target = Join-Path (Split-Path -Parent $venvPython) 'pythonw.exe'
    $arguments = '-B "' + (Join-Path $PSScriptRoot 'Launch.pyw') + '"'
    $icon = (Join-Path $PSScriptRoot 'assets\converter.ico') + ',0'
}
if (-not (Test-Path -LiteralPath $target -PathType Leaf)) { throw "Missing launcher: $target" }
if (-not (Test-Path -LiteralPath $DesktopDirectory -PathType Container)) { throw "Desktop folder not found: $DesktopDirectory" }
$shortcutPath = Join-Path $DesktopDirectory "$name.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $target
$shortcut.Arguments = $arguments
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.IconLocation = $icon
$shortcut.Description = $name
$shortcut.Save()
Write-Output "Shortcut: $shortcutPath"
