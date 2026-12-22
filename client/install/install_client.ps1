# install_client.ps1 — B.1 (клиент-сервер, ветка dev/client-server; артефакт пилота, НЕ в README, 0 правок Django).
# Ярлык на рабочем столе: http://<server>/accounts/login/ (без ввода адреса). Задача планировщика «WorkSafeNotify»
# (раз в 15 мин) curl -H "Authorization: Bearer <токен>" http://<server>/accounts/api/unread/ → count>0 → toast.
#
# Идемпотентно, per-user, без админа (ярлык/задача — CurrentUser). Токен агента задаётся ПРИ УСТАНОВКЕ
# (не в ярлыке — в задаче; не кука, не роль; механизм отдельный от role_required). Endpoint unread на СТАРОЙ
# версии сервера отсутствует — задача молча получает 404/405 (ожидаемо до B.2), это НЕ ошибка установки.
#
# Использование:
#   pwsh -File install_client.ps1 -ServerUrl http://192.168.199.163 [-TokenFile "$env:USERPROFILE\worksafe-token.txt"]
#
# Проверка (изолированная, без реального сервера — см. mock в коммите): ярлык создан, задача зарегистрирована,
# без сети curl молчит/toast не показывается (критерий 8.0.2 «без сети молчит») — не блокирует.

[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [ValidatePattern('^https?://[A-Za-z0-9_.:-]+(:\d+)?(/[^?#]*)?$')]
    [string]$ServerUrl,

    [string]$TokenFile = (Join-Path $env:USERPROFILE 'worksafe-token.txt'),

    [switch]$WhatIf
)

$ErrorActionPreference = 'Stop'

$loginUrl = $ServerUrl.TrimEnd('/') + '/accounts/login/'
$notifyUrl = $ServerUrl.TrimEnd('/') + '/accounts/api/unread/'
$desktop = [Environment]::GetFolderPath('Desktop')
$shortcutPath = Join-Path $desktop 'WorkSafeCenter.lnk'
$taskName = 'WorkSafeNotify'

$tokenValue = if (Test-Path -LiteralPath $TokenFile) { (Get-Content -LiteralPath $TokenFile -Raw | ForEach-Object { $_.Trim() }) -join '' } else { '' }
$tokenArg = if ($tokenValue) { "-s -H `"Authorization: Bearer $tokenValue`"" } else { '-s' }

if ($WhatIf) {
    Write-Output "[whatif] ярлык: $shortcutPath -> $loginUrl"
    Write-Output "[whatif] задача: $taskName -> curl $tokenArg `"$notifyUrl`" (токен из $TokenFile, если файл непустой)"
    return
}

# 1) ярлык (per-user, идемпотентно: перезаписываем существующий)
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($shortcutPath)
$sc.TargetPath = $loginUrl
$sc.WorkingDirectory = $desktop
$sc.Description = 'WorkSafeCenter — вход без ввода адреса'
$sc.Save()
Write-Output "ярлык: $shortcutPath -> $loginUrl"

# 2) задача планировщика (CurrentUser, раз в 15 минут; curl молчит при недоступном сервере — не блокирует)
$action = New-ScheduledTaskAction -Execute 'curl.exe' -Argument "$tokenArg `"$notifyUrl`""
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 15) -RepetitionDuration ([TimeSpan]::MaxValue)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Write-Output "задача: $taskName (раз в 15 мин, curl $notifyUrl; без сети/старой версии — 404/молчание, не ошибка установки)"

# 3) токен: файл не создаём (секрет не генерируем, не печатаем). Без файла задача без заголовка (401 на B.2).
if (-not (Test-Path -LiteralPath $TokenFile)) {
    Write-Output "токен не задан (файл $TokenFile отсутствует) — заголовок Authorization не добавляется (401 на B.2). Создайте файл с токеном и повторите (идемпотентно)."
} else {
    Write-Output "токен: файл $TokenFile (значение не печатается)"
}
Write-Output 'установка завершена (ярлык+задача; сервер НЕ менялся; реального деплоя в этой сессии не было)'