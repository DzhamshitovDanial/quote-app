param(
    [string]$PythonwPath = "",
    [string]$TargetUser = "",
    [string]$ExePath = ""
)

$ErrorActionPreference = "Stop"

$TaskName = "FocusQuote"
$ScriptPath = Join-Path $PSScriptRoot "focus_popup.py"

function Resolve-ExePath {
    param([string]$ProjectDir)

    $candidates = @(
        (Join-Path $ProjectDir "FocusQuote.exe"),
        (Join-Path (Split-Path -Parent $ProjectDir) "FocusQuote.exe")
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) {
            return (Resolve-Path $candidate).Path
        }
    }
    return $null
}

function Resolve-PythonwPath {
    param([string]$ProjectDir)

    $venvPythonw = Join-Path $ProjectDir ".venv\Scripts\pythonw.exe"
    if (Test-Path $venvPythonw) {
        return $venvPythonw
    }

    $pythonCmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($pythonCmd) {
        try {
            $resolved = & $pythonCmd.Source -c "import sys, pathlib; p = pathlib.Path(sys.executable).with_name('pythonw.exe'); print(p if p.exists() else '')" 2>$null
            if ($LASTEXITCODE -eq 0 -and $resolved -and (Test-Path $resolved.Trim())) {
                return $resolved.Trim()
            }
        }
        catch {
        }
    }

    $pythonwCmd = Get-Command pythonw.exe -ErrorAction SilentlyContinue
    if ($pythonwCmd -and (Test-Path $pythonwCmd.Source)) {
        return $pythonwCmd.Source
    }

    return $null
}

$UseExe = $false
if (-not [string]::IsNullOrWhiteSpace($ExePath) -and (Test-Path $ExePath)) {
    $ExePath = (Resolve-Path $ExePath).Path
    $UseExe = $true
}
elseif (-not (Test-Path $ScriptPath)) {
    $detectedExe = Resolve-ExePath -ProjectDir $PSScriptRoot
    if ($detectedExe) {
        $ExePath = $detectedExe
        $UseExe = $true
    }
}

if (-not $UseExe) {
    if (-not (Test-Path $ScriptPath)) {
        Write-Error "Не найден ни FocusQuote.exe, ни основной скрипт: $ScriptPath"
        exit 1
    }

    if ([string]::IsNullOrWhiteSpace($PythonwPath) -or -not (Test-Path $PythonwPath)) {
        $PythonwPath = Resolve-PythonwPath -ProjectDir $PSScriptRoot
    }

    if (-not $PythonwPath) {
        Write-Error "Не удалось найти pythonw.exe. Убедитесь, что Python 3 установлен и доступен в PATH."
        exit 1
    }
}

if ([string]::IsNullOrWhiteSpace($TargetUser)) {
    $TargetUser = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
}

try {
    $svc = New-Object -ComObject Schedule.Service
    $svc.Connect()

    $td = $svc.NewTask(0)
    $td.RegistrationInfo.Description = "FocusQuote: карточка против прокрастинации при входе, разблокировке и выходе из сна"
    $td.RegistrationInfo.Author = $TargetUser

    $td.Principal.UserId = $TargetUser
    $td.Principal.LogonType = 3
    $td.Principal.RunLevel = 0

    $td.Settings.Enabled = $true
    $td.Settings.DisallowStartIfOnBatteries = $false
    $td.Settings.StopIfGoingOnBatteries = $false
    $td.Settings.StartWhenAvailable = $true
    $td.Settings.MultipleInstances = 2
    $td.Settings.ExecutionTimeLimit = "PT10M"
    $td.Settings.AllowDemandStart = $true

    # 1. При входе в систему (TASK_TRIGGER_LOGON = 9)
    $tLogon = $td.Triggers.Create(9)
    $tLogon.Enabled = $true
    $tLogon.UserId = $TargetUser

    # 2. При разблокировке экрана (TASK_TRIGGER_SESSION_STATE_CHANGE = 11, TASK_SESSION_UNLOCK = 8)
    $tUnlock = $td.Triggers.Create(11)
    $tUnlock.Enabled = $true
    $tUnlock.StateChange = 8
    $tUnlock.UserId = $TargetUser

    # 3. При выходе из спящего режима (S3 Power-Troubleshooter EventID 1 + Windows 11 Modern Standby EventID 507 + Kernel-Power EventID 107)
    $tWake = $td.Triggers.Create(0)
    $tWake.Enabled = $true
    $tWake.Subscription = '<QueryList><Query Id="0" Path="System"><Select Path="System">*[System[(Provider[@Name=''Microsoft-Windows-Power-Troubleshooter''] and EventID=1) or (Provider[@Name=''Microsoft-Windows-Kernel-Power''] and (EventID=507 or EventID=107))]]</Select></Query></QueryList>'

    $action = $td.Actions.Create(0)
    if ($UseExe) {
        $action.Path = if ($ExePath -match '\s') { "`"$ExePath`"" } else { $ExePath }
        $action.Arguments = ""
        $action.WorkingDirectory = Split-Path -Parent $ExePath
    }
    else {
        $action.Path = if ($PythonwPath -match '\s') { "`"$PythonwPath`"" } else { $PythonwPath }
        $action.Arguments = "`"$ScriptPath`""
        $action.WorkingDirectory = $PSScriptRoot
    }

    $rootFolder = $svc.GetFolder("\")
    $rootFolder.RegisterTaskDefinition($TaskName, $td, 6, $null, $null, 3) | Out-Null

    Write-Host "Задача '$TaskName' успешно создана в Планировщике заданий Windows." -ForegroundColor Green
    if ($UseExe) {
        Write-Host "Приложение: $ExePath"
    }
    else {
        Write-Host "Интерпретатор: $PythonwPath"
        Write-Host "Скрипт: $ScriptPath"
    }
}
catch {
    Write-Error "Не удалось зарегистрировать задачу '$TaskName'. Попробуйте запустить PowerShell от имени администратора. Детали: $_"
    exit 1
}
