#Requires -Version 5.1
<#
    env.ps1 — единственный источник правды о среде (dot-source, без param-блока):
    архитектура, каталоги артефактов/моделей/установки Python, поиск интерпретатора,
    STANZA_RESOURCES_DIR. Кандидатов Python перечисляет только Get-PythonCandidates
    (порядок FR-15, все версии, метки Source); install.ps1 и inventory.ps1 обязаны
    пользоваться им: Find-Python фильтрует пригодный 3.15 для шагов установки,
    inventory классифицирует все версии, Get-PythonInfo зондирует конкретный путь.

    Ничего не пишет: библиотека пригодна для -Check (режим только чтение).
#>

# Инсталляторы (Git/Python) пишут PATH в User/Machine, но уже запущенный процесс
# видит старый $env:Path. Пересобираем его из реестра после установки компонентов.
function Refresh-ProcessPath {
    $mp = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $up = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = (@($mp, $up) | Where-Object { $_ }) -join ';'
}

# Git для Windows при /VERYSILENT не обязательно дописывает себя в PATH.
# Ищем бинарник по известным местам и подмешиваем его каталог в процесс.
function Find-GitPath {
    $cmd = Get-Command git -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source) { return $cmd.Source }
    $cands = @(
        (Join-Path $env:ProgramFiles 'Git\cmd\git.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Git\cmd\git.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Git\cmd\git.exe'),
        (Join-Path $env:LOCALAPPDATA 'Git\cmd\git.exe')
    )
    foreach ($p in $cands) {
        if ($p -and (Test-Path -LiteralPath $p -PathType Leaf)) { return $p }
    }
    return ''
}

function Ensure-GitOnPath {
    $p = Find-GitPath
    if ($p) {
        $dir = Split-Path -Parent $p
        if (($env:Path -split ';') -notcontains $dir) { $env:Path = $dir + ';' + $env:Path }
    }
    return $p
}

# Node.js нужен агенту Pi; сам MCP-сервер и скрипты правила работают на Python.
# MSI ставит в %ProgramFiles%\nodejs и пишет PATH в Machine — уже запущенный
# процесс видит старый PATH, поэтому ищем бинарник и в известном месте (как для Git).
function Find-NodePath {
    $cmd = Get-Command node -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source) { return $cmd.Source }
    $cands = @(
        (Join-Path $env:ProgramFiles 'nodejs\node.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'nodejs\node.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\nodejs\node.exe')
    )
    foreach ($p in $cands) {
        if ($p -and (Test-Path -LiteralPath $p -PathType Leaf)) { return $p }
    }
    return ''
}

function Ensure-NodeOnPath {
    $p = Find-NodePath
    if ($p) {
        $dir = Split-Path -Parent $p
        if (($env:Path -split ';') -notcontains $dir) { $env:Path = $dir + ';' + $env:Path }
    }
    return $p
}

function Test-IsAdmin {
    try {
        $wid = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
        return $wid.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    } catch { return $false }
}

function Get-MachineArch {
    $a = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    if (-not $a) { $a = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture }
    if (-not $a) { return 'UNKNOWN' }
    return (($a -replace '^x86[-_]?64$', 'AMD64' -replace '^x64$', 'AMD64').ToUpperInvariant())
}

function Get-ProjectRoot {
    return (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
}

function Get-DefaultArtifactDir { param([string]$Root = (Get-ProjectRoot))
    return (Join-Path $Root '.tmp')
}
function Get-DefaultTargetDir {
    return (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python315')
}

# Файлы установки живут в installer\: единственный источник путей для всех скриптов.
function Get-InstallerDir { param([string]$Root = (Get-ProjectRoot))
    return (Join-Path $Root 'installer')
}
function Get-LockPath { param([string]$Root = (Get-ProjectRoot))
    return (Join-Path (Get-InstallerDir $Root) 'requirements.lock')
}
function Get-DefaultModelsDir { param([string]$Root = (Get-ProjectRoot))
    return (Join-Path $Root '.stanza\models')
}

# Единственный источник STANZA_RESOURCES_DIR: явный -ModelsDir > process env > каталог проекта.
# В -Check режимы переменная НЕ меняется и НЕ создаётся.
function Get-StanzaResourcesDir {
    param([string]$Root = (Get-ProjectRoot), [string]$ModelsDir = '')
    if ($ModelsDir) { return (Resolve-Path -LiteralPath $ModelsDir -ErrorAction SilentlyContinue).Path }
    if ($env:STANZA_RESOURCES_DIR) { return $env:STANZA_RESOURCES_DIR }
    return (Get-DefaultModelsDir $Root)
}

function Get-PythonInfo {
    param([string]$Path)
    if (-not $Path -or -not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $null }
    try { $Path = (Resolve-Path -LiteralPath $Path).Path } catch { }
    $ver = $null; $bits = $null
    try {
        # PS 5.1: конвейер `cmd | Select-Object -First 1` обрывается досрочно и оставляет
        # $LASTEXITCODE = -1, поэтому код возврата читаем ДО срезания вывода.
        # @(...) обязателен: без него одиночная строка индексируется посимвольно и
        # $verRaw[0] вернёт "3" вместо "3.15.2".
        $verRaw = @(& $Path -c "import sys;print('%d.%d.%d' % sys.version_info[:3])" 2>$null)
        if ($LASTEXITCODE -eq 0 -and $verRaw.Count -gt 0) { $ver = "$($verRaw[0])".Trim() }
        $bitsRaw = @(& $Path -c "import struct;print(struct.calcsize('P') * 8)" 2>$null)
        if ($LASTEXITCODE -eq 0 -and $bitsRaw.Count -gt 0) { $bits = "$($bitsRaw[0])".Trim() }
    } catch { }
    if (-not $ver) { return $null }
    $ver = "$ver".Trim(); $bits = "$bits".Trim()
    $storeAlias = $Path -match '\\WindowsApps\\'
    $dir = Split-Path -Parent $Path
    $pep668 = $false
    foreach ($marker in @((Join-Path $dir 'Lib\EXTERNALLY-MANAGED'), (Join-Path $dir 'EXTERNALLY-MANAGED'))) {
        if (Test-Path -LiteralPath $marker) { $pep668 = $true; break }
    }
    # Проверка прав БЕЗ записи (Get-Acl): -Check режимы не меняют файлы.
    $writable = $true
    try {
        $acl = Get-Acl -LiteralPath $dir -ErrorAction Stop
        $me = [Security.Principal.WindowsIdentity]::GetCurrent()
        $sid = $me.User.Value
        $allow = $false; $deny = $false
        foreach ($r in $acl.Access) {
            # Сравниваем SID, а не IdentityReference.Value: на локализованной Windows имя
            # аккаунта ("PC\user") никогда не совпадёт с SID, и каталог ложно считается
            # недоступным для записи.
            $rid = $null
            try { $rid = $r.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value } catch { }
            if (-not $rid) { try { $rid = $r.IdentityReference.Value } catch { } }
            if ($rid -ne $sid) { continue }
            if ($r.AccessControlType -eq 'Deny' -and ($r.FileSystemRights -band [Security.AccessControl.FileSystemRights]::Write)) { $deny = $true }
            if ($r.AccessControlType -eq 'Allow' -and ($r.FileSystemRights -band [Security.AccessControl.FileSystemRights]::Write)) { $allow = $true }
        }
        if ($deny -or -not $allow) { $writable = $false }
    } catch { }
    $reason = ''
    if ($storeAlias) { $reason = 'store-alias' }
    elseif ($ver -notmatch '^3\.15\.') { $reason = 'wrong-version' }
    elseif ($bits -ne '64') { $reason = 'wrong-bits' }
    elseif (-not $writable) { $reason = 'not-writable' }
    elseif ($pep668) { $reason = 'pep668' }
    return [pscustomobject]@{
        Path = $Path; Version = $ver; Bits = $bits; StoreAlias = $storeAlias
        ExternallyManaged = $pep668; Writable = $writable; Reason = $reason
        Usable = [string]::IsNullOrEmpty($reason)
    }
}

function Get-PythonCandidates {
    <#
    Общий перечислитель кандидатов Python — единственный источник списка путей
    для Find-Python (шаги установки) и inventory.ps1 (диагностика всех версий).

    Порядок FR-15: py -0p -> реестр PythonCore (все подразделы и версии) ->
    стандартные пути -> PATH (только с -IncludePath).
    Возвращает объекты { Path; Source; Is315 }, где Is315: $true / $false /
    $null = версия неизвестна до зонда (PATH, явный -Python).

    Зондов python НЕ запускает (кроме однократного `py -0p`): бюджет зондов
    остаётся у потребителя (Get-PythonInfo / Get-InvPyProbe). Ничего не пишет.
    #>
    param([string]$Explicit = '', [string]$TargetDir = '', [switch]$IncludePath)
    $out = New-Object System.Collections.Generic.List[object]
    $seen = @{}
    function Add-Cand {
        param([string]$Path, $Is315, [string]$Source)
        if (-not $Path) { return }
        $k = "$Path".ToLowerInvariant()
        if ($seen.ContainsKey($k)) { return }
        $seen[$k] = $true
        $out.Add([pscustomobject]@{ Path = "$Path"; Source = $Source; Is315 = $Is315 })
    }

    if ($Explicit) { Add-Cand $Explicit $null 'явный -Python' }

    # 1. py -0p: все строки, все версии (метка 3.15 — из самой строки)
    if (Get-Command py -ErrorAction SilentlyContinue) {
        try {
            foreach ($line in @(& py -0p 2>$null)) {
                $m = [regex]::Match("$line", '([A-Za-z]:\\[^\r\n"]*\.exe)')
                if (-not $m.Success) { continue }
                Add-Cand $m.Groups[1].Value.Trim() ("$line" -match '-V:\s*3\.15') 'py -0p'
            }
        } catch { }
    }

    # 2. реестр PythonCore: HKCU/HKLM/WOW6432Node, все версии, все подразделы.
    #    Значения ExecutablePath/(default)/InstallPath — как читал Find-Python.
    foreach ($h in @('HKCU:\Software\Python\PythonCore',
                     'HKLM:\SOFTWARE\Python\PythonCore',
                     'HKLM:\SOFTWARE\WOW6432Node\Python\PythonCore')) {
        if (-not (Test-Path $h)) { continue }
        foreach ($k in @(Get-ChildItem $h -ErrorAction SilentlyContinue)) {
            $is315 = ("$($k.PSChildName)" -match '^3\.15')
            foreach ($sub in @(Get-ChildItem $k.PSPath -ErrorAction SilentlyContinue)) {
                try { $key = Get-ItemProperty -LiteralPath $sub.PSPath -ErrorAction Stop } catch { continue }
                foreach ($v in @($key.'ExecutablePath', $key.'(default)', $key.InstallPath)) {
                    if (-not $v) { continue }
                    if ("$v" -match 'python(?:\.exe)?$') {
                        $p = "$v"
                        if ($p -notmatch '\.exe$') { $p = Join-Path $p 'python.exe' }
                        Add-Cand $p $is315 'реестр PythonCore'
                    } elseif (Test-Path -LiteralPath (Join-Path "$v" 'python.exe')) {
                        Add-Cand (Join-Path "$v" 'python.exe') $is315 'реестр PythonCore'
                    }
                }
            }
        }
    }

    # 3. стандартные пути (TargetDir — только для шагов установки)
    if ($TargetDir) { Add-Cand (Join-Path $TargetDir 'python.exe') $true 'стандартный путь' }
    foreach ($p in @((Join-Path $env:LOCALAPPDATA 'Programs\Python\Python315\python.exe'),
                     'C:\Program Files\Python315\python.exe',
                     'C:\Program Files\Python\Python315\python.exe')) {
        Add-Cand $p $true 'стандартный путь'
    }

    # 4. PATH: без запуска python (Get-Command), плюс ms-store алиас как отдельный кандидат
    if ($IncludePath) {
        $pathPy = ''
        try { $pathPy = [string](Get-Command python -ErrorAction SilentlyContinue).Source } catch { }
        if ($pathPy) { Add-Cand $pathPy $null 'PATH' }
        $waPy = "$env:LOCALAPPDATA\Microsoft\WindowsApps\python.exe"
        if (Test-Path -LiteralPath $waPy) { Add-Cand $waPy $null 'PATH (ms-store алиас)' }
    }
    # Без запятой-обёртки: `,@(...)` дал бы двойной массив, и @(Get-PythonCandidates)
    # вернул бы один элемент-массив вместо списка кандидатов.
    return $out.ToArray()
}

function Find-Python {
    # -AllowUnusable — внутренний switch (публичного флага нет: решение владельца #82-B).
    # Шаги установки его не передают: найденный непригодный Python возвращается как firstBad,
    # и вызывающий решает сам: python без -Yes → BLOCK, с -Yes → скачивает 3.15.2; venv → BLOCK.
    param([string]$Explicit = '', [string]$TargetDir = '', [switch]$AllowUnusable)
    if (-not $TargetDir) { $TargetDir = Get-DefaultTargetDir }
    $firstBad = $null
    foreach ($c in (Get-PythonCandidates -Explicit $Explicit -TargetDir $TargetDir -IncludePath)) {
        # Шаги установки: только ветка 3.15 (поведение прежнее). Is315=$null — версия
        # неизвестна до зонда (PATH/явный путь), такие кандидаты зондируются как раньше.
        if ($c.Is315 -eq $false) { continue }
        $info = Get-PythonInfo -Path $c.Path
        if (-not $info) { continue }
        if ($AllowUnusable -or $info.Usable) { return $info }
        # запоминаем первую непригодную находку: вызывающий увидит причину в firstBad
        if (-not $firstBad) { $firstBad = $info }
    }
    return $firstBad
}
