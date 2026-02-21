$ErrorActionPreference = "Stop"

$outDir = Join-Path $PSScriptRoot "pdf"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

function Download-File([string]$Url, [string]$OutFile) {
  Write-Host "Downloading: $Url"
  $tmp = "$OutFile.tmp"
  try {
    Invoke-WebRequest -Uri $Url -OutFile $tmp -UseBasicParsing
    Move-Item -Force $tmp $OutFile
    Write-Host "Saved: $OutFile"
  } finally {
    if (Test-Path $tmp) { Remove-Item -Force $tmp }
  }
}

# Open-access PDFs (arXiv).
$items = @(
  @{
    name = "Freyja (join discovery in data lakes)"
    url  = "https://arxiv.org/pdf/2412.06637.pdf"
    file = "Freyja_2412.06637.pdf"
  },
  @{
    name = "Valentine (dataset discovery / schema matching benchmark)"
    url  = "https://arxiv.org/pdf/2010.07386.pdf"
    file = "Valentine_2010.07386.pdf"
  },
  @{
    name = "Ditto (entity matching with pretrained LMs)"
    url  = "https://arxiv.org/pdf/2004.00584.pdf"
    file = "Ditto_2004.00584.pdf"
  },
  @{
    name = "PICARD (constrained decoding for Text-to-SQL)"
    url  = "https://arxiv.org/pdf/2109.05093.pdf"
    file = "PICARD_2109.05093.pdf"
  },
  @{
    name = "SANTOS (data lake table union search; related to discovery)"
    url  = "https://arxiv.org/pdf/2209.13589.pdf"
    file = "SANTOS_2209.13589.pdf"
  },
  @{
    name = "HoloClean (data repairing / data cleaning)"
    url  = "https://arxiv.org/pdf/1702.00820.pdf"
    file = "HoloClean_1702.00820.pdf"
  }
)

foreach ($it in $items) {
  $target = Join-Path $outDir $it.file
  if (Test-Path $target) {
    Write-Host "Skip (exists): $($it.file)"
    continue
  }
  Download-File -Url $it.url -OutFile $target
}

Write-Host ""
Write-Host "Done. PDFs saved to: $outDir"
Write-Host "Note: TOPJoin / some system papers may need manual download from publisher pages."

