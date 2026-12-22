$ErrorActionPreference='Stop'
$docx="F:\\论文监控\\thesis-workflow-new-2026-3-9\\thesis-workflow-new-2026-1-29\\output\\chaozhou_final_safe_revision\\潮州智联大厦空调工程设计_终稿候选_版式内容细修版.docx"
$out="F:\\论文监控\\thesis-workflow-new-2026-3-9\\thesis-workflow-new-2026-1-29\\output\\chaozhou_final_safe_revision\\final_toc_header_work\\heading_pages_word.json"
$word=New-Object -ComObject Word.Application
$word.Visible=$false
$word.DisplayAlerts=0
$doc=$null
try {
  $doc=$word.Documents.Open($docx,$false,$true)
  $items=@()
  for ($i=1; $i -le $doc.Paragraphs.Count; $i++) {
    $p=$doc.Paragraphs.Item($i)
    $lvl=[int]$p.OutlineLevel
    if ($lvl -ge 1 -and $lvl -le 3) {
      $txt=$p.Range.Text
      $txt=$txt -replace "[`r`a\x07]", ""
      $txt=$txt.Trim()
      if ($txt.Length -gt 0) {
        $items += [PSCustomObject]@{Index=$i; Level=$lvl; Text=$txt; Page=[int]$p.Range.Information(3)}
      }
    }
  }
  $items | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $out -Encoding UTF8
} finally {
  if ($doc -ne $null) { $doc.Close($false) }
  $word.Quit()
}