param(
    [Parameter(Mandatory = $true)][string]$SourcePath,
    [Parameter(Mandatory = $true)][string]$OutputPath
)

$ErrorActionPreference = 'Stop'
$wps = $null
$document = $null

try {
    $resolvedSource = (Resolve-Path -LiteralPath $SourcePath).Path
    $outputDirectory = Split-Path -Parent $OutputPath
    if (-not (Test-Path -LiteralPath $outputDirectory)) {
        New-Item -ItemType Directory -Path $outputDirectory -Force | Out-Null
    }
    $wpsType = [type]::GetTypeFromProgID('KWPS.Application')
    if ($null -eq $wpsType) {
        throw 'KWPS.Application not registered.'
    }
    $wps = [Activator]::CreateInstance($wpsType)
    $wps.Visible = $false
    $wps.DisplayAlerts = 0
    $document = $wps.Documents.Open($resolvedSource, $false, $true)
    $document.Repaginate()
    $document.ExportAsFixedFormat($OutputPath, 17)
    $document.Close($false)
    $file = Get-Item -LiteralPath $OutputPath
    [pscustomobject]@{
        available = $true;
        success = $true;
        backend = 'wps_com';
        pdf_path = $file.FullName;
        size_bytes = $file.Length;
        message = 'WPS COM PDF export succeeded.';
    } | ConvertTo-Json -Compress
}
catch {
    [pscustomobject]@{
        available = ($null -ne [type]::GetTypeFromProgID('KWPS.Application'));
        success = $false;
        backend = 'wps_com';
        pdf_path = '';
        size_bytes = 0;
        message = $_.Exception.Message;
    } | ConvertTo-Json -Compress
    exit 1
}
finally {
    if ($null -ne $document) {
        try { $document.Close($false) } catch {}
        try { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($document) } catch {}
        $document = $null
    }
    if ($null -ne $wps) {
        try { $wps.Quit() } catch {}
        try { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($wps) } catch {}
        $wps = $null
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
