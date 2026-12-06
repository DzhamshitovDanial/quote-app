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
        Write-Host "Задача '$TaskName' не найдена в Планировщике заданий." -ForegroundColor Yellow
        exit 0
    }

    $rootFolder.DeleteTask($TaskName, 0)
    Write-Host "Задача '$TaskName' успешно удалена из Планировщика заданий Windows." -ForegroundColor Green
}
catch {
    Write-Error "Не удалось удалить задачу '$TaskName'. Попробуйте запустить PowerShell от имени администратора. Детали: $_"
    exit 1
}
