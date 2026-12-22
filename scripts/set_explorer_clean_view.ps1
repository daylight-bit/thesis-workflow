param(
    [ValidateSet("clean", "dev")]
    [string]$Mode = "clean"
)

$ErrorActionPreference = "Stop"

$scriptPath = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Resolve-Path (Join-Path $scriptPath "..")
$repoRootPath = $repoRoot.Path

$hiddenInsideOutput = @(
    "_dev_test_artifacts",
    "charts",
    "figures"
)

function Test-VisibleRootItem {
    param([System.IO.FileSystemInfo]$Item)
    return ($Item.Name -eq "output" -or $Item.Name.StartsWith("00_"))
}

function Add-HiddenAttribute {
    param([System.IO.FileSystemInfo]$Item)
    try {
        $Item.Attributes = $Item.Attributes -bor [System.IO.FileAttributes]::Hidden
    } catch {
        Write-Warning "Unable to hide item: $($Item.Name)"
    }
}

function Remove-HiddenAttribute {
    param([System.IO.FileSystemInfo]$Item)
    try {
        $Item.Attributes = $Item.Attributes -band (-bnot [System.IO.FileAttributes]::Hidden)
    } catch {
        Write-Warning "Unable to unhide item: $($Item.Name)"
    }
}

if ($Mode -eq "clean") {
    Get-ChildItem -LiteralPath $repoRootPath -Force | ForEach-Object {
        if (Test-VisibleRootItem $_) {
            Remove-HiddenAttribute $_
        } else {
            Add-HiddenAttribute $_
        }
    }

    $outputPath = Join-Path $repoRootPath "output"
    if (Test-Path -LiteralPath $outputPath) {
        Get-ChildItem -LiteralPath $outputPath -Force | ForEach-Object {
            if ($hiddenInsideOutput -contains $_.Name) {
                Add-HiddenAttribute $_
            } else {
                Remove-HiddenAttribute $_
            }
        }
    }

    Write-Host "Explorer clean view enabled. Visible root entries: 00_论文成品入口, output"
    exit 0
}

Get-ChildItem -LiteralPath $repoRootPath -Force | ForEach-Object {
    Remove-HiddenAttribute $_
}

$outputPath = Join-Path $repoRootPath "output"
if (Test-Path -LiteralPath $outputPath) {
    Get-ChildItem -LiteralPath $outputPath -Force | ForEach-Object {
        Remove-HiddenAttribute $_
    }
}

Write-Host "Explorer developer view enabled. Hidden attributes removed from root entries and output children."
