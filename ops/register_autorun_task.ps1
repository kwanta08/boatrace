# ペーパートレードの当日運用（boatev autorun）を、毎朝タスクスケジューラから起動するように登録する。
# 実行PCで 1 回だけ実行する（-Force なので再実行すると登録を置き換える）。
#
# 止め方：
#   今日だけ・止め続ける : data\today\autorun\STOP を作る（消すまで毎朝すぐ終わる）
#   すぐ止める           : Stop-ScheduledTask -TaskName BoatEvPaperTrade（実行中の子は最後まで走る）
#   翌日以降も起動しない : Disable-ScheduledTask -TaskName BoatEvPaperTrade（戻すのは Enable-）
#
# -StartDate を省くと初回は「次に来る -At の時刻」。初回が現在より前なら登録せず止まる
#（StartWhenAvailable で登録直後に起動し、当日の本番記録ができるのを防ぐ）。
#
# 例：powershell -NoProfile -ExecutionPolicy Bypass -File ops\register_autorun_task.ps1 -StartDate 2026-12-24
param(
    [string]$TaskName = 'BoatEvPaperTrade',
    [string]$At = '05:40',
    [string]$StartDate = ''
)

$ErrorActionPreference = 'Stop'

$repo = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $repo '.venv\Scripts\pythonw.exe'
$config = Join-Path $repo 'config.yaml'
if (-not (Test-Path -LiteralPath $pythonw -PathType Leaf)) {
    throw "pythonw.exe が無い: $pythonw"
}
if (-not (Test-Path -LiteralPath $config -PathType Leaf)) {
    throw "config.yaml が無い: $config"
}

$time = [datetime]::ParseExact($At, 'HH:mm', [System.Globalization.CultureInfo]::InvariantCulture)
if ($StartDate -eq '') {
    # 既定：次に来る -At の時刻（今がその時刻より前なら今日、後なら翌日）
    $startAt = (Get-Date).Date.Add($time.TimeOfDay)
    if ($startAt -le (Get-Date)) { $startAt = $startAt.AddDays(1) }
} else {
    $start = [datetime]::ParseExact($StartDate, 'yyyy-MM-dd', [System.Globalization.CultureInfo]::InvariantCulture)
    $startAt = $start.Date.Add($time.TimeOfDay)
}
if ($startAt -le (Get-Date)) {
    # 過去の初回は StartWhenAvailable で登録直後に起動してしまうので止める
    throw ("初回の日時が現在より前: {0:yyyy-MM-dd HH:mm}（-StartDate / -At を直す）" -f $startAt)
}

$action = New-ScheduledTaskAction -Execute $pythonw `
    -Argument ('-m boatev autorun --config "{0}"' -f $config) `
    -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Daily -At $startAt
$settings = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit (New-TimeSpan -Hours 20) `
    -MultipleInstances IgnoreNew `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal `
    -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Settings $settings -Principal $principal -Force | Out-Null

$task = Get-ScheduledTask -TaskName $TaskName
$info = Get-ScheduledTaskInfo -TaskName $TaskName
Write-Output ("TaskName       : {0}" -f $task.TaskName)
Write-Output ("State          : {0}" -f $task.State)
Write-Output ("Execute        : {0}" -f $task.Actions[0].Execute)
Write-Output ("Arguments      : {0}" -f $task.Actions[0].Arguments)
Write-Output ("WorkingDir     : {0}" -f $task.Actions[0].WorkingDirectory)
Write-Output ("Trigger start  : {0}" -f $task.Triggers[0].StartBoundary)
Write-Output ("Principal      : {0} / {1} / {2}" -f $task.Principal.UserId, $task.Principal.LogonType, $task.Principal.RunLevel)
Write-Output ("TimeLimit      : {0}" -f $task.Settings.ExecutionTimeLimit)
Write-Output ("MultiInstances : {0}" -f $task.Settings.MultipleInstances)
Write-Output ("StartWhenAvail : {0}" -f $task.Settings.StartWhenAvailable)
Write-Output ("NoStartOnBatt  : {0} / StopOnBatt: {1}" -f $task.Settings.DisallowStartIfOnBatteries, $task.Settings.StopIfGoingOnBatteries)
Write-Output ("NextRunTime    : {0}" -f $info.NextRunTime)
Write-Output ("LastRunTime    : {0}" -f $info.LastRunTime)
Write-Output ("LastTaskResult : {0}" -f $info.LastTaskResult)
