$ErrorActionPreference = "Stop"

$TaskName = "FocusQuote"

try {
    $svc = New-Object -ComObject Schedule.Service
    $svc.Connect()
    $rootFolder = $svc.GetFolder("\")

    $existing = $null
    try {
        $existing = $rootFolder.GetTask($TaskName)
    }
    catch {
        $existing = $null
    }

    if ($null -eq $existing) {
        Write-Host "Task '$TaskName' was not found in Task Scheduler." -ForegroundColor Yellow
        exit 0
    }

    $rootFolder.DeleteTask($TaskName, 0)
    Write-Host "Task '$TaskName' removed successfully from Windows Task Scheduler." -ForegroundColor Green
}
catch {
    Write-Error "Failed to remove task '$TaskName'. Try running PowerShell as Administrator. Details: $_"
    exit 1
}
