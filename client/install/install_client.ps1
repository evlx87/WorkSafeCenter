# install_client.ps1 — установка клиента WorkSafeCenter (Windows 10/11).
#
# Создаёт:
#   1) ярлык на рабочем столе «WorkSafeCenter» -> http://<сервер>/accounts/login/
#      (вход без ввода адреса);
#   2) помощник %LOCALAPPDATA%\WorkSafeCenter\WorkSafeNotify.ps1 — опрашивает
#      /accounts/api/unread/ с токеном агента и показывает системный toast при
#      непрочитанных уведомлениях (count > 0);
#   3) задачу планировщика «WorkSafeNotify» — запуск помощника раз в 15 минут.
#
# Идемпотентно, per-user (без прав администратора). Токен агента берётся из файла
# при установке (не в ярлыке, не в куках, не в роли). Если файла токена нет, задача
# работает без заголовка Authorization (сервер ответит 401 — это ожидаемо, не ошибка
# установки). Без сети или при недоступном сервере помощник молча завершается.
#
# Использование:
#   powershell -NoProfile -ExecutionPolicy Bypass -File install_client.ps1 -ServerUrl http://192.168.1.10
#   либо просто дважды щёлкнуть install_client.cmd.
#
# Проверка без изменений: добавить -WhatIf.

param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^https?://[A-Za-z0-9_.:-]+(:\d+)?(/[^?#]*)?$')]
    [string]$ServerUrl,

    [string]$TokenFile = (Join-Path $env:USERPROFILE 'worksafe-token.txt'),

    [switch]$WhatIf
)

$ErrorActionPreference = 'Stop'

$loginUrl = $ServerUrl.TrimEnd('/') + '/accounts/login/'
$desktop = [Environment]::GetFolderPath('Desktop')
$shortcutPath = Join-Path $desktop 'WorkSafeCenter.lnk'
$taskName = 'WorkSafeNotify'
$helperDir = Join-Path $env:LOCALAPPDATA 'WorkSafeCenter'
$helperPath = Join-Path $helperDir 'WorkSafeNotify.ps1'

if ($WhatIf) {
    Write-Output "[whatif] ярлык: $shortcutPath -> $loginUrl"
    Write-Output "[whatif] помощник: $helperPath (опрос unread + toast)"
    Write-Output "[whatif] задача: $taskName -> powershell -WindowStyle Hidden -File $helperPath (раз в 15 мин)"
    Write-Output "[whatif] токен: $TokenFile (если файл существует)"
    return
}

# 1) Ярлык на рабочем столе (per-user, идемпотентно: перезаписываем существующий).
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($shortcutPath)
$sc.TargetPath = $loginUrl
$sc.WorkingDirectory = $desktop
$sc.Description = 'WorkSafeCenter — вход без ввода адреса'
$sc.Save()
Write-Output "ярлык: $shortcutPath -> $loginUrl"

# 2) Помощник уведомлений: опрос unread + системный toast; при ошибке — тихий выход.
if (-not (Test-Path -LiteralPath $helperDir)) {
    New-Item -ItemType Directory -Path $helperDir -Force | Out-Null
}
$helperTemplate = @'
# WorkSafeNotify.ps1 — проверка уведомлений WorkSafeCenter (создан install_client.ps1).
# Вызывается задачей планировщика «WorkSafeNotify» раз в 15 минут.
# Без сети / недоступный сервер / нет токена / 401 / 404 — тихий выход (по замыслу).
$ErrorActionPreference = 'Stop'

$ServerUrl = '__SERVER_URL__'
$TokenFile = '__TOKEN_FILE__'
$NotifyUrl = $ServerUrl.TrimEnd('/') + '/accounts/api/unread/'

function Show-Toast {
    param([string]$Title, [string]$Message)
    [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
    $template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent(
        [Windows.UI.Notifications.ToastTemplateType]::ToastText02)
    $nodes = $template.GetElementsByTagName('text')
    $nodes.Item(0).AppendChild($template.CreateTextNode($Title)) | Out-Null
    $nodes.Item(1).AppendChild($template.CreateTextNode($Message)) | Out-Null
    $toast = [Windows.UI.Notifications.ToastNotification]::new($template)
    [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('WorkSafeCenter').Show($toast)
}

try {
    $headers = @{}
    if (Test-Path -LiteralPath $TokenFile) {
        $token = (Get-Content -LiteralPath $TokenFile -Raw).Trim()
        if ($token) {
            $headers['Authorization'] = 'Bearer ' + $token
        }
    }
    $response = Invoke-RestMethod -Uri $NotifyUrl -Headers $headers -Method Get -TimeoutSec 10
    $count = [int]$response.count
    if ($count -gt 0) {
        Show-Toast -Title 'WorkSafeCenter' -Message ('Непрочитанных уведомлений: ' + $count)
    }
} catch {
    exit 0
}
'@
$helperContent = $helperTemplate.Replace('__SERVER_URL__', $ServerUrl.Replace("'", "''")).Replace('__TOKEN_FILE__', $TokenFile.Replace("'", "''"))
# Пишем с BOM: PowerShell 5.1 (Windows 10/11 по умолчанию) читает .ps1 без BOM как ANSI.
$utf8Bom = New-Object System.Text.UTF8Encoding($true)
[System.IO.File]::WriteAllText($helperPath, $helperContent, $utf8Bom)
Write-Output "помощник: $helperPath (записан с BOM для PowerShell 5.1)"

# 3) Задача планировщика «WorkSafeNotify» (CurrentUser, раз в 15 минут; без админа).
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$helperPath`""
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 15) -RepetitionDuration ([TimeSpan]::MaxValue)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Write-Output "задача: $taskName (раз в 15 мин; без сети/старой версии сервера — тихо, не ошибка установки)"

# 4) Токен: файл не создаём (секрет не генерируем и не печатаем).
if (-not (Test-Path -LiteralPath $TokenFile)) {
    Write-Output "токен: файл $TokenFile отсутствует — задача работает без заголовка Authorization (сервер ответит 401)."
    Write-Output "       Создайте файл с токеном с сервера (/srv/worksafecenter/secrets/agent_token) и повторите установку (идемпотентно)."
} else {
    Write-Output "токен: файл $TokenFile (значение не печатается)"
}
Write-Output 'установка завершена: ярлык, помощник уведомлений и задача планировщика созданы (сервер не изменялся).'