$PytestArgs = @($args)

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
# 无论 Codex 从哪个工作目录调用，pytest 都必须以项目根目录解析配置和相对路径。
Set-Location -LiteralPath $ProjectRoot
$runner = Join-Path $PSScriptRoot 'run_portable_python.ps1'
& $runner -m pytest @PytestArgs
exit $LASTEXITCODE
