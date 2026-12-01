# 大肥鱼服务看护 —— 后端(8000) / 中继(8765) 挂了就自动拉起
#
# 为什么需要它：这两个服务都是手工 Start-Process 起的，挂了没有任何提示。
# 2026-12-01 早上就是这样：后端半夜停了，12 小时后才被人发现。
#
# 用法：
#   powershell -ExecutionPolicy Bypass -File tools\watchdog.ps1              # 常驻看护（默认，每 30 秒）
#   powershell -ExecutionPolicy Bypass -File tools\watchdog.ps1 -Once        # 只拉一次缺的，然后退出
#   powershell -ExecutionPolicy Bypass -File tools\watchdog.ps1 -Interval 60 # 改检查间隔
#
# 安全设计（重要）：
#   1. 自动重启有上限：10 分钟内最多 3 次。超了就停手并写日志 ——
#      反复重启会反复复位板子（DTR），那本身就是二次伤害，不如让人来看。
#   2. 只判"端口在不在听"，不判业务是否正确；真业务问题靠 tools/selftest.py。

param(
    [switch]$Once,
    [int]$Interval = 30,
    [int]$MaxRestarts = 3,
    [int]$WindowMinutes = 10
)

$ErrorActionPreference = 'Continue'

$Root      = Split-Path -Parent $PSScriptRoot
$Python    = 'D:\Aurabot\work\venv-monitor\Scripts\python.exe'
$Node      = 'C:\Users\Ayan\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe'
$RelayDir  = Join-Path $Root 'robot\relay'
$Log       = 'D:\Aurabot\work\watchdog.log'
$Restarts  = @{}

function Write-Log([string]$msg) {
    $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $msg"
    $line | Out-File -FilePath $Log -Append -Encoding utf8
    Write-Host $line
}

function Test-Port([int]$port) {
    $c = New-Object System.Net.Sockets.TcpClient
    try {
        $ok = $c.ConnectAsync('127.0.0.1', $port).Wait(1200)
        return $ok -and $c.Connected
    } catch { return $false } finally { $c.Close() }
}

function Test-BackendProcess {
    $p = Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
         Where-Object { $_.CommandLine -match 'app\.py' }
    return [bool]$p
}

function Start-Backend {
    if (Test-BackendProcess) {
        Write-Log "后端进程在但端口没通 —— 可能正在启动或已卡死，先不重复拉起"
        return $false
    }
    Start-Process $Python -ArgumentList 'app.py','--port','COM7' `
        -WorkingDirectory $Root -WindowStyle Hidden `
        -RedirectStandardOutput 'D:\Aurabot\work\monitor-out.log' `
        -RedirectStandardError  'D:\Aurabot\work\monitor-err.log'
    Write-Log "已拉起后端 app.py --port COM7"
    return $true
}

function Start-Relay {
    if (-not (Test-Path $Node)) { Write-Log "找不到 node：$Node"; return $false }
    Start-Process $Node -ArgumentList 'relay.mjs' -WorkingDirectory $RelayDir -WindowStyle Hidden `
        -RedirectStandardOutput 'D:\Aurabot\work\relay-out.log' `
        -RedirectStandardError  'D:\Aurabot\work\relay-err.log'
    Write-Log "已拉起中继 relay.mjs"
    return $true
}

function Test-RateLimit([string]$key) {
    $now = Get-Date
    if (-not $Restarts.ContainsKey($key)) { $Restarts[$key] = @() }
    $Restarts[$key] = @($Restarts[$key] | Where-Object { ($now - $_).TotalMinutes -lt $WindowMinutes })
    if ($Restarts[$key].Count -ge $MaxRestarts) { return $false }
    $Restarts[$key] += $now
    return $true
}

function Invoke-Check {
    $fixed = 0
    if (-not (Test-Port 8000)) {
        if (Test-RateLimit 'backend') {
            if (Start-Backend) { $fixed++ }
        } else {
            Write-Log "后端在 $WindowMinutes 分钟内已重启 $MaxRestarts 次，停止自动拉起 —— 请人工看 monitor-err.log"
        }
    }
    if (-not (Test-Port 8765)) {
        if (Test-RateLimit 'relay') {
            if (Start-Relay) { $fixed++ }
        } else {
            Write-Log "中继在 $WindowMinutes 分钟内已重启 $MaxRestarts 次，停止自动拉起 —— 请人工看 relay-err.log"
        }
    }
    return $fixed
}

# ------------------------------------------------------------------ 入口
if ($Once) {
    $n = Invoke-Check
    if ($n -eq 0) { Write-Log "两个服务都在跑，不用动" }
    Start-Sleep -Seconds 3
    "后端 8000: " + $(if (Test-Port 8000) { 'OK' } else { 'DOWN' })
    "中继 8765: " + $(if (Test-Port 8765) { 'OK' } else { 'DOWN' })
    exit 0
}

Write-Log "看护启动：每 ${Interval}s 检查 8000/8765，重启上限 ${MaxRestarts} 次/${WindowMinutes} 分钟；日志 $Log"
$lastState = ''
while ($true) {
    $b = Test-Port 8000
    $r = Test-Port 8765
    $state = "$b/$r"
    if ($state -ne $lastState) {
        Write-Log ("状态变化  后端=" + $(if ($b) { 'UP' } else { 'DOWN' }) + "  中继=" + $(if ($r) { 'UP' } else { 'DOWN' }))
        $lastState = $state
    }
    if (-not $b -or -not $r) { Invoke-Check | Out-Null }
    Start-Sleep -Seconds $Interval
}
