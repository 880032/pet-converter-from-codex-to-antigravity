function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE." }
}

function Initialize-ConverterEnvironment {
    param([string]$ProjectRoot, [string]$WorkDirectory, [string]$Python, [string]$Requirements)
    $WorkDirectory = [IO.Path]::GetFullPath($WorkDirectory)
    New-Item -ItemType Directory -Force -Path $WorkDirectory | Out-Null
    if (-not $Python) {
        $runtime = Join-Path $WorkDirectory 'python-runtime'
        $Python = Join-Path $runtime 'python\python.exe'
        if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
            $asset = 'cpython-3.13.18+20261124-x86_64-pc-windows-msvc-install_only.tar.gz'
            $url = 'https://github.com/astral-sh/python-build-standalone/releases/download/20261124/' + $asset
            $digest = '9C22438C8F107DC88505394A87A61AAB3504D33D1CE4E22EB177381E5E9B244F'
            $archive = Join-Path $WorkDirectory $asset
            if ((-not (Test-Path -LiteralPath $archive -PathType Leaf)) -or
                ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $digest)) {
                Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $archive
            }
            if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $digest) {
                throw 'Python archive SHA-256 does not match.'
            }
            $staging = Join-Path $WorkDirectory ('python-runtime-' + [guid]::NewGuid().ToString('n'))
            New-Item -ItemType Directory -Path $staging | Out-Null
            Invoke-Checked 'tar.exe' @('-xzf', $archive, '-C', $staging)
            if (-not (Test-Path -LiteralPath (Join-Path $staging 'python\python.exe') -PathType Leaf)) {
                throw 'Python archive did not contain the expected runtime.'
            }
            [IO.Directory]::Move($staging, $runtime)
        }
    } else {
        $Python = (Get-Command $Python -ErrorAction Stop).Source
    }
    Invoke-Checked $Python @('-B', '-c', "import platform, sys, tkinter; assert sys.version_info[:2] == (3,13) and platform.machine().upper() == 'AMD64', 'Use Windows x64 CPython 3.13 with Tk'")
    $venv = Join-Path $WorkDirectory 'venv'
    $venvPython = Join-Path $venv 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
        Invoke-Checked $Python @('-B', '-m', 'venv', $venv)
    }
    Invoke-Checked $venvPython @('-B', '-m', 'pip', '--disable-pip-version-check', 'install',
        '--cache-dir', (Join-Path $WorkDirectory 'pip-cache'), '--only-binary=:all:',
        '-r', (Join-Path $ProjectRoot $Requirements)) | Out-Host
    return $venvPython
}
