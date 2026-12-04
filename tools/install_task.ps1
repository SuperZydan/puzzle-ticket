# Registers the "PuzzleTicket" scheduled task: daily at 3:00 AM, as the current
# Windows user, only while that user is logged on (so git and the Discord env var
# work). No wake-from-sleep and no catch-up: if the PC is off or asleep at 3:00,
# that day is skipped.
#
#   powershell -ExecutionPolicy Bypass -File tools\install_task.ps1
param([string]$Time = "3:00AM", [string]$TaskName = "PuzzleTicket")

$root = Split-Path -Parent $PSScriptRoot
$py = (Get-Command python -ErrorAction Stop).Source
$pyw = Join-Path (Split-Path $py) "pythonw.exe"
if (-not (Test-Path $pyw)) { $pyw = $py }

$action = New-ScheduledTaskAction -Execute $pyw -Argument "`"$root\src\run_ticket.py`"" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2) `
    -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$settings.StartWhenAvailable = $false
$settings.WakeToRun = $false

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal `
    -Settings $settings -Description "Daily Puzzle Ticket: one-hour GPU run against Bitcoin Puzzle #160." -Force |
    Select-Object TaskName, State
