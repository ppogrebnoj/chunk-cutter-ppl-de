#Requires -Version 5.1
function Invoke-Step_python {
    param([object]$Ctx)
    $info = Find-Python -Explicit $Ctx.Python -TargetDir $Ctx.TargetDir -AllowUnusable:$Ctx.AllowUnusable
    if ($info -and $info.Usable) {
        return New-StepResult -Id 'python' -Status OK -Detail "Python $($info.Version) $($info.Bits)bit: $($info.Path)"
    }
    if ($info -and $Ctx.AllowUnusable) {
        # Recoverable нестандартный Python (not-writable/pep668): продолжаем с предупреждением,
        # не скачивая 3.15.2. Пригодность созданного venv проверит шаг venv.
        return New-StepResult -Id 'python' -Status OK `
            -Detail "Python $($info.Version) $($info.Bits)bit (unusable: $($info.Reason)); proceeding under -AllowUnusable: $($info.Path)" `
            -Warnings @("python unusable: $($info.Reason); -AllowUnusable")
    }
    if (-not $Ctx.Yes) {
        $d = if ($info) { "found Python $($info.Version) but unusable: $($info.Reason)" } else { 'Python 3.15 x64 not found' }
        return New-StepResult -Id 'python' -Status BLOCK -Rc 2 -Detail $d -NextCmd 'bootstrap.ps1 -Yes -Steps python'
    }
    $exe = Join-Path $Ctx.ArtifactDir 'python-3.15.2-amd64.exe'
    $dl = Invoke-Download -Url 'https://www.python.org/ftp/python/3.15.2/python-3.15.2-amd64.exe' -Dest $exe -Retries $Ctx.Retries
    if (-not $dl.ok) {
        return New-StepResult -Id 'python' -Status DELIVERY -Rc 5 -Retryable $true -Detail "Python installer download failed: $($dl.detail)" -NextCmd 'bootstrap.ps1 -Resume -Steps python'
    }
    $run = Invoke-ObservedProcess -FilePath $exe -Step 'python' `
        -ArgumentList @('/quiet', 'InstallAllUsers=0', 'PrependPath=1', 'Include_launcher=1', 'Include_test=0') `
        -Sub 'установка Python 3.15.2' -ArtifactDir $Ctx.ArtifactDir `
        -PulseMsg 'установка…' -TickMs 500
    $rc = $run.rc
    if ($rc -ne 0) {
        return New-StepResult -Id 'python' -Status FAIL -Rc 3 -Retryable $true -Detail "python installer rc=$rc (see $($run.stderr))" -NextCmd 'bootstrap.ps1 -Resume -Steps python'
    }
    # /quiet возвращается до того, как инсталлятор дописал реестр и PATH:
    # опрашиваем Find-Python вместо однократной проверки в том же процессе.
    $again = $null
    $deadline = [DateTime]::UtcNow.AddSeconds(180)
    do {
        $again = Find-Python -Explicit $Ctx.Python -TargetDir $Ctx.TargetDir
        if ($again -and $again.Usable) { break }
        Write-ProgressPulse -Step 'python' -Sub 'проверка установки' -Msg 'ожидание реестра и PATH…'
        Start-Sleep -Seconds 3
    } while ([DateTime]::UtcNow -lt $deadline)
    if (-not $again -or -not $again.Usable) {
        return New-StepResult -Id 'python' -Status FAIL -Rc 3 -Retryable $true -Detail 'installer finished but Python 3.15 x64 still not usable after 180s' -NextCmd 'bootstrap.ps1 -Resume -Steps python'
    }
    return New-StepResult -Id 'python' -Status OK -Detail "Python installed: $($again.Path)"
}
