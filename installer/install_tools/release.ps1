#Requires -Version 5.1
<#
    release.ps1 — сборка ассетов релиза установки (вызывается CI по тегу v*).

    Версия берётся из MCP-chunk-cutter-ppl-de/version.json (единственный источник):
        "server_version": "X.Y.Z"  ->  тег vX.Y.Z
    Ассеты: bootstrap.ps1(.sha256), chunk-cutter-ppl-de-source.zip(.sha256)
    и RELEASE_BODY.md (одновременно --notes-file и плоский ассет).
    Хеши и коды выхода в теле релиза НЕ захардкожены: они читаются из
    .sha256-файлов и docs/flags.json. Хеш в README не публикуется.
#>
[CmdletBinding()]
param(
    [string]$Root = '',
    [string]$OutDir = '',
    [string]$Tag = ''
)
$ErrorActionPreference = 'Stop'
if (-not $Root) { $Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path }
if (-not $OutDir) { $OutDir = Join-Path $Root '.tmp\release' }
if (-not (Test-Path -LiteralPath $OutDir)) { New-Item -ItemType Directory -Force -Path $OutDir | Out-Null }
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Get-Sha { param([string]$Path) (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant() }
function Get-ProjectVersion {
    param([string]$ProjectRoot)
    $vjson = Join-Path $ProjectRoot 'MCP-chunk-cutter-ppl-de\version.json'
    if (-not (Test-Path -LiteralPath $vjson)) { throw 'нет MCP-chunk-cutter-ppl-de/version.json — неоткуда взять версию' }
    try { $data = [IO.File]::ReadAllText($vjson, $utf8) | ConvertFrom-Json } catch { throw "version.json не парсится: $_" }
    $version = [string]$data.server_version
    if ($version -notmatch '^\d+\.\d+\.\d+$') { throw "version.json: некорректная версия '$version'" }
    return $version
}

$version = Get-ProjectVersion $Root
if (-not $Tag) { $Tag = "v$version" }
if ($Tag -ne "v$version") {
    throw "тег $Tag не совпадает с версией version.json (v$version); версию берём оттуда"
}

$bootstrap = Join-Path $Root 'bootstrap.ps1'
if (-not (Test-Path -LiteralPath $bootstrap)) { throw 'нет bootstrap.ps1' }
$sumComputed = Get-Sha $bootstrap
# Контрольная сумма лежит рядом с bootstrap.ps1 в корне и публикуется плоским ассетом.
$sumFile = Join-Path $Root 'bootstrap.ps1.sha256'
[IO.File]::WriteAllText($sumFile, "$sumComputed  bootstrap.ps1`n", $utf8)
# Тело релиза берёт хеш из .sha256-файла, а не из захардкоженной строки.
$sum = (((Get-Content -LiteralPath $sumFile -Raw -Encoding ASCII) -split '\s+')[0]).ToLowerInvariant()
if ($sum -ne $sumComputed) { throw "bootstrap.ps1.sha256 не совпадает с файлом: $sum != $sumComputed" }
Copy-Item -LiteralPath $bootstrap -Destination (Join-Path $OutDir 'bootstrap.ps1') -Force
[IO.File]::WriteAllText((Join-Path $OutDir 'bootstrap.ps1.sha256'), "$sum  bootstrap.ps1`n", $utf8)

$stage = Join-Path $OutDir 'source'
if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
New-Item -ItemType Directory -Force -Path $stage | Out-Null
$skip = @('.git', '.tmp', '.venv', '.stanza', '__pycache__')
Get-ChildItem -LiteralPath $Root -Force | Where-Object { $skip -notcontains $_.Name } | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination $stage -Recurse -Force
}
$zip = Join-Path $OutDir 'chunk-cutter-ppl-de-source.zip'
if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
# Не Compress-Archive: он не ставит флаг UTF-8 у имён внутри архива, и кириллические
# имена распаковываются в mojibake. CreateFromDirectory с явным entryNameEncoding=UTF8
# записывает флаг, и имена читаются правильно везде.
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory(
    $stage, $zip,
    [System.IO.Compression.CompressionLevel]::Optimal,
    $false,
    (New-Object System.Text.UTF8Encoding($false)))
$zsumComputed = Get-Sha $zip
[IO.File]::WriteAllText("$zip.sha256", "$zsumComputed  chunk-cutter-ppl-de-source.zip`n", $utf8)
$zsum = (((Get-Content -LiteralPath "$zip.sha256" -Raw -Encoding ASCII) -split '\s+')[0]).ToLowerInvariant()
if ($zsum -ne $zsumComputed) { throw "source.zip.sha256 не совпадает с архивом: $zsum != $zsumComputed" }

# Единственный источник кодов выхода — реестр флагов (docs/flags.json).
$regPath = Join-Path $Root 'docs\flags.json'
if (-not (Test-Path -LiteralPath $regPath)) { throw 'нет docs/flags.json' }
$reg = Get-Content -LiteralPath $regPath -Raw -Encoding UTF8 | ConvertFrom-Json
$codes = @($reg.exit_codes.PSObject.Properties | Sort-Object { [int]$_.Name } |
    ForEach-Object { "$($_.Name): $($_.Value)" }) -join '; '
if (-not $codes) { throw 'docs/flags.json: пустые exit_codes' }

# Одинарный here-string: $base/$want/$got остаются буквальными в сниппете.
$template = @'
# chunk-cutter-ppl-de __VERSION__ — установка (тег __TAG__)

Версия взята из MCP-chunk-cutter-ppl-de/version.json. Хеши ниже прочитаны из ассетов этого релиза.

SHA256 bootstrap.ps1: __SUM__
SHA256 chunk-cutter-ppl-de-source.zip: __ZSUM__

### 1. Скачать и проверить — установка не запускается

Одна строка намеренно: консоль Windows PowerShell 5.1 вставляет многострочные блоки в обратном порядке строк.

```powershell
$b = "https://github.com/ppogrebnoj/chunk-cutter-ppl-de/releases/latest/download"; curl.exe -fsSL --retry 4 --retry-all-errors -o bootstrap.ps1 "$b/bootstrap.ps1"; curl.exe -fsSL --retry 4 --retry-all-errors -o bootstrap.ps1.sha256 "$b/bootstrap.ps1.sha256"; if ($LASTEXITCODE) { throw 'download failed' }; if ((Get-FileHash .\bootstrap.ps1 -Algorithm SHA256).Hash.ToLowerInvariant() -ne ((Get-Content .\bootstrap.ps1.sha256 -Raw).Trim() -split '\s+')[0].ToLowerInvariant()) { throw 'SHA256 mismatch' } else { 'SHA256 OK' }
```

### 2. Вставить одну строку, при желании поправить путь и нажать Enter

```powershell
powershell -NoP -Exec Bypass -File .\bootstrap.ps1 -Yes
```

Другой каталог: `powershell -NoP -Exec Bypass -File .\bootstrap.ps1 -Yes -ProjectDir "D:\chunk-cutter-ppl-de"`. По умолчанию `%USERPROFILE%\chunk-cutter-ppl-de`.

Коды выхода (docs/flags.json): __CODES__.
Агент: -Json, -ProgressJson, install-report.json, progress.ndjson.
Без -Json видны `[доставка n/8]`, `[n/12]`, объём загрузки, ETA и пульс долгих шагов.
'@
$body = $template.Replace('__VERSION__', $version).Replace('__TAG__', $Tag).
    Replace('__SUM__', $sum).Replace('__ZSUM__', $zsum).Replace('__CODES__', $codes)
[IO.File]::WriteAllText((Join-Path $OutDir 'RELEASE_BODY.md'), $body, $utf8)
Write-Host "version=$version tag=$Tag"
Write-Host "bootstrap.ps1 SHA256=$sum"
Write-Host "source zip SHA256=$zsum"
Write-Host "assets: $OutDir"
