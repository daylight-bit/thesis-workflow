$ErrorActionPreference='Stop'
$docx="F:\\论文监控\\thesis-workflow-new-2026-3-9\\thesis-workflow-new-2026-1-29\\output\\chaozhou_final_safe_revision\\潮州智联大厦空调工程设计_终稿候选_图形版式修正版.docx"
$pdf="F:\\论文监控\\thesis-workflow-new-2026-3-9\\thesis-workflow-new-2026-1-29\\output\\chaozhou_final_safe_revision\\render_check_图形版式修正版_最终复核\\rendered.pdf"
$word=New-Object -ComObject Word.Application
$word.Visible=$false
$word.DisplayAlerts=0
$doc=$null
try {
  $doc=$word.Documents.Open($docx,$false,$true)
  $doc.ExportAsFixedFormat($pdf,17)
  $stats=[ordered]@{
    pages=$doc.ComputeStatistics(2);
    paragraphs=$doc.Paragraphs.Count;
    tables=$doc.Tables.Count;
    sections=$doc.Sections.Count;
    inline_shapes=$doc.InlineShapes.Count;
    shapes=$doc.Shapes.Count;
    fields=$doc.Fields.Count
  }
  $stats | ConvertTo-Json -Compress | Set-Content -LiteralPath "F:\\论文监控\\thesis-workflow-new-2026-3-9\\thesis-workflow-new-2026-1-29\\output\\chaozhou_final_safe_revision\\render_check_图形版式修正版_最终复核\\_export_word_pdf_readonly.log" -Encoding UTF8
} finally {
  if ($doc -ne $null) { $doc.Close($false) }
  $word.Quit()
}