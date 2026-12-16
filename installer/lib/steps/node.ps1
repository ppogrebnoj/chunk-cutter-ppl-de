#Requires -Version 5.1
function Invoke-Step_node {
    param([object]$Ctx)
    # Node.js нужен агенту Pi; MCP-сервер и скрипты правила работают на Python.
    $nodePath = Find-NodePath
    if ($nodePath) {
        $ver = ''
        try { $ver = (@(& $nodePath --version 2>$null) -join ' ').Trim() } catch { }
        $detail = "Node.js already available: $nodePath"
        if ($ver) { $detail += " ($ver)" }
        return New-StepResult -Id 'node' -Status SKIP -Detail $detail
    }
    if (-not $Ctx.Yes) {
        return New-StepResult -Id 'node' -Status BLOCK -Rc 2 -Detail 'Node.js missing; use -Yes' -NextCmd 'bootstrap.ps1 -Yes -Steps node'
    }
    # MSI для всех пользователей требует прав администратора: без них msiexec /qn
    # падает молча (1603), поэтому права проверяем заранее и даём внятный BLOCK.
    if (-not (Test-IsAdmin)) {
        return New-StepResult -Id 'node' -Status BLOCK -Rc 2 -Detail 'Node.js MSI (all users) requires an elevated PowerShell (Run as administrator)' -NextCmd 'PowerShell от имени администратора: bootstrap.ps1 -Yes -Steps node'
    }
    $ver = '26.15.0'
    $msiName = "node-v$ver-x64.msi"
    $base = "https://nodejs.org/dist/v$ver"
    # nodejs.org публикует SHASUMS256.txt на всю директорию версии; берём из него
    # хеш конкретного MSI и сверяем загрузку (как source.zip в bootstrap).
    $sums = Join-Path $Ctx.ArtifactDir 'node-SHASUMS256.txt'
    $dl = Invoke-Download -Url "$base/SHASUMS256.txt" -Dest $sums -Retries $Ctx.Retries
    if (-not $dl.ok) {
        return New-StepResult -Id 'node' -Status DELIVERY -Rc 5 -Retryable $true -Detail "Node.js SHASUMS256.txt download failed: $($dl.detail)" -NextCmd 'bootstrap.ps1 -Resume -Steps node'
    }
    $want = ''
    foreach ($line in @(Get-Content -LiteralPath $sums -ErrorAction SilentlyContinue)) {
        $parts = "$line" -split '\s+'
        if ($parts.Count -ge 2 -and $parts[1] -eq $msiName -and $parts[0] -match '^[0-9a-fA-F]{64}$') {
            $want = $parts[0].ToLowerInvariant(); break
        }
    }
    if (-not $want) {
        return New-StepResult -Id 'node' -Status DELIVERY -Rc 5 -Retryable $true -Detail "SHASUMS256.txt has no $msiName entry" -NextCmd 'bootstrap.ps1 -Resume -Steps node'
    }
    $msi = Join-Path $Ctx.ArtifactDir $msiName
    $dl = Invoke-Download -Url "$base/$msiName" -Dest $msi -Sha256 $want -Retries $Ctx.Retries
    if (-not $dl.ok) {
        return New-StepResult -Id 'node' -Status DELIVERY -Rc 5 -Retryable $true -Detail "Node.js MSI download failed: $($dl.detail)" -NextCmd 'bootstrap.ps1 -Resume -Steps node'
    }
    $run = Invoke-ObservedProcess -FilePath 'msiexec.exe' -Step 'node' `
        -ArgumentList @('/i', $msi, '/qn', '/norestart') `
        -Sub "установка Node.js $ver (MSI, все пользователи)" -ArtifactDir $Ctx.ArtifactDir `
        -PulseMsg 'установка…' -TickMs 500
    # 3010 = установка успешна, требуется перезагрузка; /norestart её не делает.
    if ($run.rc -ne 0 -and $run.rc -ne 3010) {
        return New-StepResult -Id 'node' -Status FAIL -Rc 3 -Retryable $true -Detail "msiexec rc=$($run.rc) (see $($run.stderr))" -NextCmd 'bootstrap.ps1 -Resume -Steps node'
    }
    # /qn возвращается до того, как MSI дописал PATH в Machine: опрашиваем
    # Find-NodePath с Refresh-ProcessPath, как шаг git после /VERYSILENT.
    $nodePath = ''
    $deadline = [DateTime]::UtcNow.AddSeconds(180)
    do {
        Refresh-ProcessPath
        $nodePath = Ensure-NodeOnPath
        if ($nodePath) { break }
        Write-ProgressPulse -Step 'node' -Sub 'проверка установки' -Msg 'ожидание PATH…'
        Start-Sleep -Seconds 3
    } while ([DateTime]::UtcNow -lt $deadline)
    if (-not $nodePath) {
        return New-StepResult -Id 'node' -Status FAIL -Rc 3 -Retryable $true -Detail "msiexec rc=$($run.rc) but node.exe not found after 180s" -NextCmd 'bootstrap.ps1 -Resume -Steps node'
    }
    return New-StepResult -Id 'node' -Status OK -Detail "Node.js installed: $nodePath"
}