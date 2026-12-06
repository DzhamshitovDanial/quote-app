$ErrorActionPreference = "Stop"

$ScriptPath = Join-Path $PSScriptRoot "focus_popup.py"
$IconPath = Join-Path $PSScriptRoot "assets\icon.ico"

if (-not (Test-Path $ScriptPath)) {
    Write-Error "Не найден основной скрипт: $ScriptPath"
    exit 1
}

function Resolve-PythonwPath {
    param([string]$ProjectDir)

    $venvPythonw = Join-Path $ProjectDir ".venv\Scripts\pythonw.exe"
    if (Test-Path $venvPythonw) {
        return $venvPythonw
    }

    $pythonCmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($pythonCmd) {
        $resolved = & $pythonCmd.Source -c "import sys, pathlib; p = pathlib.Path(sys.executable).with_name('pythonw.exe'); print(p if p.exists() else '')" 2>$null
        if ($LASTEXITCODE -eq 0 -and $resolved -and (Test-Path $resolved.Trim())) {
            return $resolved.Trim()
        }
    }

    $pythonwCmd = Get-Command pythonw.exe -ErrorAction SilentlyContinue
    if ($pythonwCmd -and (Test-Path $pythonwCmd.Source)) {
        return $pythonwCmd.Source
    }

    return $null
}

$PythonwPath = Resolve-PythonwPath -ProjectDir $PSScriptRoot
if (-not $PythonwPath) {
    Write-Error "Не удалось найти pythonw.exe. Убедитесь, что Python 3 установлен и доступен в PATH."
    exit 1
}

$DesktopDir = [Environment]::GetFolderPath("Desktop")
$ShortcutTargets = @(
    (Join-Path $DesktopDir "FocusQuote.lnk"),
    (Join-Path $PSScriptRoot "FocusQuote.lnk")
)

$WshShell = New-Object -ComObject WScript.Shell
foreach ($LnkPath in $ShortcutTargets) {
    $Shortcut = $WshShell.CreateShortcut($LnkPath)
    $Shortcut.TargetPath = $PythonwPath
    $Shortcut.Arguments = "`"$ScriptPath`" --settings"
    $Shortcut.WorkingDirectory = $PSScriptRoot
    $Shortcut.Description = "Настройки FocusQuote"
    if (Test-Path $IconPath) {
        $Shortcut.IconLocation = "$IconPath,0"
    }
    $Shortcut.Save()
    Write-Host "Создан ярлык: $LnkPath" -ForegroundColor Green
}
