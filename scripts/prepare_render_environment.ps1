param([switch]$Json)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$bundledLibreOffice = Join-Path $projectRoot 'runtime\libreoffice\program\soffice.exe'
$candidates = @(
    $env:THESIS_LIBREOFFICE_EXE,
    $bundledLibreOffice,
    (Join-Path $env:ProgramFiles 'LibreOffice\program\soffice.exe'),
    (Join-Path ${env:ProgramFiles(x86)} 'LibreOffice\program\soffice.exe')
) | Where-Object { $_ -and (Test-Path -LiteralPath $_) }

$wpsAvailable = $null -ne [type]::GetTypeFromProgID('KWPS.Application')
$libreOfficePath = if ($candidates.Count -gt 0) { (Resolve-Path -LiteralPath $candidates[0]).Path } else { '' }
$result = [ordered]@{
    wps_com_available = $wpsAvailable
    libreoffice_available = [bool]$libreOfficePath
    libreoffice_path = $libreOfficePath
    formal_render_ready = ($wpsAvailable -or [bool]$libreOfficePath)
    message = if ($wpsAvailable -or $libreOfficePath) { 'Real pagination renderer detected.' } else { 'No WPS COM or LibreOffice; formal Word delivery is blocked.' }
}
if ($Json) { $result | ConvertTo-Json -Compress } else { $result | Format-List }
