$ErrorActionPreference = "Stop"

$ScriptPath = Join-Path $PSScriptRoot "focus_popup.py"
$IconPath = Join-Path $PSScriptRoot "assets\icon.ico"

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

$ExePath = if (Test-Path $ScriptPath) { $null } else { Resolve-ExePath -ProjectDir $PSScriptRoot }
$PythonwPath = $null
if (-not $ExePath) {
    if (-not (Test-Path $ScriptPath)) {
        Write-Error "Neither FocusQuote.exe nor main script was found: $ScriptPath"
        exit 1
    }
    $PythonwPath = Resolve-PythonwPath -ProjectDir $PSScriptRoot
    if (-not $PythonwPath) {
        Write-Error "Could not locate pythonw.exe. Ensure Python 3 is installed and available in PATH."
        exit 1
    }
}

$DesktopDir = [Environment]::GetFolderPath("Desktop")
$ShortcutTargets = @(
    (Join-Path $DesktopDir "FocusQuote.lnk"),
    (Join-Path $PSScriptRoot "FocusQuote.lnk")
)

$WshShell = New-Object -ComObject WScript.Shell
foreach ($LnkPath in $ShortcutTargets) {
    $Shortcut = $WshShell.CreateShortcut($LnkPath)
    if ($ExePath) {
        $Shortcut.TargetPath = $ExePath
        $Shortcut.Arguments = "--settings"
        $Shortcut.WorkingDirectory = Split-Path -Parent $ExePath
    }
    else {
        $Shortcut.TargetPath = $PythonwPath
        $Shortcut.Arguments = "`"$ScriptPath`" --settings"
        $Shortcut.WorkingDirectory = $PSScriptRoot
    }
    $Shortcut.Description = "FocusQuote Settings"
    if (Test-Path $IconPath) {
        $Shortcut.IconLocation = "$IconPath,0"
    }
    elseif ($ExePath) {
        $Shortcut.IconLocation = "$ExePath,0"
    }
    $Shortcut.Save()
    Write-Host "Shortcut created: $LnkPath" -ForegroundColor Green
}
