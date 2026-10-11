<#
The Phase 4 write-up's Word pass (plan: docs/plans/08-phase4-writeup.md).

It opens pandoc's .docx in a hidden Word, and then:
- sets an A4 page, the fonts and one table style;
- fits the figures to the text width;
- updates the table of contents;
- saves the draft, and exports a PDF to look at.

Word always quits, even after an error. Only the instance this script started is touched.
#>
param(
    [Parameter(Mandatory = $true)][string]$Docx,
    [Parameter(Mandatory = $true)][string]$Out,
    [Parameter(Mandatory = $true)][string]$Pdf
)
$ErrorActionPreference = 'Stop'

# Word colours are BGR integers: r + 256 * g + 65536 * b.
$Ink = 29 + 256 * 36 + 65536 * 48      # #1d2430
$Blue = 31 + 256 * 95 + 65536 * 153    # #1f5f99
$Muted = 91 + 256 * 100 + 65536 * 114  # #5b6472
$Font = 'Calibri'

function Set-StyleFont($Doc, [string]$Name, [double]$Size, [int]$Color, [int]$Bold) {
    try {
        $style = $Doc.Styles.Item($Name)
        $style.Font.Name = $Font
        if ($Size -gt 0) { $style.Font.Size = $Size }
        if ($Color -ge 0) { $style.Font.Color = $Color }
        if ($Bold -ge 0) { $style.Font.Bold = $Bold }
    }
    catch { Write-Output "note: style '$Name' not set: $($_.Exception.Message)" }
}

# Only a Word this script started may be hidden, used and quit. If COM hands back a Word that
# was already running (yours, with your documents), stop before touching it.
$before = @(Get-Process WINWORD -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$word = New-Object -ComObject Word.Application
$after = @(Get-Process WINWORD -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$ours = @($after | Where-Object { $before -notcontains $_ })
if ($ours.Count -eq 0) {
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) | Out-Null
    throw 'COM returned a Word that was already running; close Word and run the pass again.'
}
# Word's methods take most arguments by reference: PowerShell needs [ref] for them.
$no = 0
try {
    $word.Visible = $false
    $word.DisplayAlerts = 0  # wdAlertsNone
    $doc = $word.Documents.Open([ref]$Docx)
    Write-Output 'step: opened'

    $cm = 28.3465
    $doc.PageSetup.PaperSize = 7  # wdPaperA4
    $doc.PageSetup.TopMargin = 2 * $cm
    $doc.PageSetup.BottomMargin = 2 * $cm
    $doc.PageSetup.LeftMargin = 2.2 * $cm
    $doc.PageSetup.RightMargin = 2.2 * $cm
    Write-Output 'step: page set'

    # Styles by their English names (Word's and pandoc's). -1 leaves a setting as it is. Loose
    # list items get no style of their own from pandoc, so Normal matters.
    foreach ($name in 'Normal', 'Body Text', 'First Paragraph', 'Compact', 'Block Text') {
        Set-StyleFont $doc $name 10.5 $Ink -1
    }
    Set-StyleFont $doc 'Heading 1' 16 $Blue -1
    Set-StyleFont $doc 'Heading 2' 13 $Ink -1
    Set-StyleFont $doc 'Heading 3' 11.5 $Ink -1
    Set-StyleFont $doc 'Title' 24 $Ink -1
    Set-StyleFont $doc 'Subtitle' 13 $Muted 0
    foreach ($name in 'Author', 'Date', 'Image Caption', 'Table Caption') {
        Set-StyleFont $doc $name 10 $Muted 0
    }
    # Quoted prompts (pandoc's Block Text): indented and italic, so they read as quotes.
    try {
        $quote = $doc.Styles.Item('Block Text')
        $quote.Font.Italic = -1
        $quote.Font.Color = $Muted
        $quote.ParagraphFormat.LeftIndent = 0.8 * $cm
        $quote.ParagraphFormat.RightIndent = 0.8 * $cm
    } catch { }
    Write-Output 'step: styles set'

    # A code block (pandoc's Source Code: one paragraph with line breaks) stays on one page. It's
    # set on the paragraphs: changing the style itself makes Word drop its monospace font.
    $kept = 0
    foreach ($paragraph in $doc.Paragraphs) {
        try {
            if ($paragraph.Style.NameLocal -eq 'Source Code') {
                $paragraph.KeepTogether = -1
                $kept++
            }
        } catch { }
    }
    Write-Output "step: $kept code blocks kept whole"

    $styled = 0
    foreach ($table in $doc.Tables) {
        try { $table.Style = 'Grid Table 4 - Accent 1'; $styled++ } catch { $table.Style = 'Table Grid' }
        $table.Range.Font.Size = 9
        $table.Rows.Item(1).HeadingFormat = -1
        $table.Rows.AllowBreakAcrossPages = 0  # a row moves to the next page whole
        # The header row stays with the first body row, and the sentence that leads into the
        # table stays with the table, so neither is stranded at the foot of a page.
        $table.Rows.Item(1).Range.ParagraphFormat.KeepWithNext = -1
        # A short table stays on one page: every row but the last keeps with the next.
        if ($table.Rows.Count -le 8) {
            for ($row = 1; $row -lt $table.Rows.Count; $row++) {
                $table.Rows.Item($row).Range.ParagraphFormat.KeepWithNext = -1
            }
        }
        try {
            $table.Range.Previous(4, 1).ParagraphFormat.KeepWithNext = -1  # wdParagraph
        } catch { Write-Output "note: no paragraph before table $styled" }
        $table.AutoFitBehavior(2)  # wdAutoFitWindow
        Write-Output "step: table $styled styled"
    }

    $width = $doc.PageSetup.PageWidth - $doc.PageSetup.LeftMargin - $doc.PageSetup.RightMargin
    $figures = 0
    foreach ($shape in $doc.InlineShapes) {
        $shape.LockAspectRatio = -1
        if ($shape.Width -gt $width) { $shape.Width = $width }
        $figures++
    }
    Write-Output 'step: figures fitted'

    foreach ($toc in $doc.TablesOfContents) { $toc.Update() }
    Write-Output 'step: contents updated'
    $doc.Fields.Update() | Out-Null
    Write-Output 'step: fields updated'

    $pages = $doc.ComputeStatistics(2)  # wdStatisticPages
    Write-Output ("tables {0} (styled {1}), figures {2}, contents {3}, pages {4}" -f `
        $doc.Tables.Count, $styled, $figures, $doc.TablesOfContents.Count, $pages)

    $format = 16  # wdFormatDocumentDefault
    $doc.SaveAs2([ref]$Out, [ref]$format)
    Write-Output 'step: saved'
    $doc.ExportAsFixedFormat($Pdf, 17)  # wdExportFormatPDF
    Write-Output 'step: pdf exported'
    # This Word has exited right after the export before (RPC_E_DISCONNECTED). Both files are
    # complete by then, so a failed close is reported, not fatal.
    try { $doc.Close([ref]$no) } catch { Write-Output "note: Word closed early: $($_.Exception.Message)" }
}
finally {
    try { $word.Quit([ref]$no) } catch { }
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) | Out-Null
    # If Word didn't quit, stop the process this script started, and only that one.
    Start-Sleep -Milliseconds 500
    foreach ($id in $ours) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
}
