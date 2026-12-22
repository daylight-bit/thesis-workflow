$PythonArgs = @($args)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Split-Path -Parent $PSScriptRoot)).Path
$privateRuntime = if ($env:THESIS_PRIVATE_RUNTIME) {
    [System.IO.Path]::GetFullPath($env:THESIS_PRIVATE_RUNTIME)
} else {
    Join-Path $projectRoot 'private_state\runtime'
}
$privateSitePackages = Join-Path $privateRuntime 'site-packages'
$pipCache = Join-Path $privateRuntime 'pip-cache'
$bundledPython = Join-Path $projectRoot 'runtime\python\python.exe'
$bundledSitePackages = Join-Path $projectRoot 'runtime\site-packages'
$codexBundledPython = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'

function Test-PythonCandidate {
    param([string]$Executable, [string[]]$PrefixArgs = @())
    if (-not $Executable -or -not (Test-Path -LiteralPath $Executable)) { return $false }
    & $Executable @PrefixArgs -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' *> $null
    return $LASTEXITCODE -eq 0
}

$pythonExecutable = ''
$pythonPrefixArgs = @()
$fileCandidates = @(
    $env:THESIS_PYTHON_EXE,
    $bundledPython,
    $codexBundledPython
) | Where-Object { $_ }
foreach ($candidate in $fileCandidates) {
    if (Test-PythonCandidate -Executable $candidate) {
        $pythonExecutable = (Resolve-Path -LiteralPath $candidate).Path
        break
    }
}

if (-not $pythonExecutable) {
    $pythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($pythonCommand -and $pythonCommand.Source -notlike '*WindowsApps*' -and
        (Test-PythonCandidate -Executable $pythonCommand.Source)) {
        $pythonExecutable = $pythonCommand.Source
    }
}
if (-not $pythonExecutable) {
    $pyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($pyLauncher -and (Test-PythonCandidate -Executable $pyLauncher.Source -PrefixArgs @('-3'))) {
        $pythonExecutable = $pyLauncher.Source
        $pythonPrefixArgs = @('-3')
    }
}
if (-not $pythonExecutable) {
    throw 'Python 3.10+ was not found. The AI must configure private_state/runtime instead of asking the user to install it.'
}

New-Item -ItemType Directory -Force -Path $privateSitePackages, $pipCache | Out-Null
$pythonPaths = @($projectRoot, $privateSitePackages)
if (Test-Path -LiteralPath $bundledSitePackages) { $pythonPaths += $bundledSitePackages }
if ($env:PYTHONPATH) { $pythonPaths += $env:PYTHONPATH }
$env:PYTHONPATH = ($pythonPaths | Select-Object -Unique) -join [System.IO.Path]::PathSeparator
$env:PIP_CACHE_DIR = $pipCache

$requiresPytest = $false
for ($index = 0; $index -lt $PythonArgs.Count; $index++) {
    if ($PythonArgs[$index] -eq 'pytest') { $requiresPytest = $true; break }
    if ($PythonArgs[$index] -eq '-m' -and $index + 1 -lt $PythonArgs.Count -and
        $PythonArgs[$index + 1] -eq 'pytest') {
        $requiresPytest = $true
        break
    }
}

if ($requiresPytest) {
    & $pythonExecutable @pythonPrefixArgs -c 'import pytest' *> $null
    $importExit = $LASTEXITCODE
    if ($importExit -ne 0) {
        $testRequirements = Join-Path $projectRoot 'requirements-test.txt'
        if (-not (Test-Path -LiteralPath $testRequirements)) {
            throw 'requirements-test.txt is missing; the test runtime cannot be bootstrapped.'
        }
        Write-Host '[runtime] pytest is missing; installing it into the private project runtime.'
        $pipArgs = @(
            '-m', 'pip', 'install', '--disable-pip-version-check',
            '--target', $privateSitePackages,
            '-r', $testRequirements
        )
        & $pythonExecutable @pythonPrefixArgs @pipArgs
        $installExit = $LASTEXITCODE
        if ($installExit -ne 0) {
            throw 'pytest installation failed; the regression suite was not executed.'
        }
        & $pythonExecutable @pythonPrefixArgs -c 'import pytest' *> $null
        $verifyExit = $LASTEXITCODE
        if ($verifyExit -ne 0) {
            throw 'pytest is still unavailable after installation; the regression suite was not executed.'
        }
    }
}

& $pythonExecutable @pythonPrefixArgs @PythonArgs
exit $LASTEXITCODE
