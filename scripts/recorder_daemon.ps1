# 錄製器守護程序:崩潰自動重啟、防重複實例。參數化——每個錄製器起一個實例。
#   爆倉流: recorder_daemon.ps1                       (預設)
#   HF 流 : recorder_daemon.ps1 -Target record_hf.py -LogName hf_recorder.log -ExtraArgs ''
# 由 Startup 資料夾的 tradeteams-liq-recorder.bat 於登入時各起一份(隱藏)。
# 停止:工作管理員結束 powershell + python,或刪 Startup 裡的 .bat 後重開機。
param(
    [string]$Target = 'record_liquidations.py',
    [string]$LogName = 'recorder.log',
    [string]$ExtraArgs = '--exchange bybit'
)

$root = Split-Path $PSScriptRoot -Parent
# 錄製腳本用相對路徑 data/ 寫檔——從 Startup 啟動時 cwd 是 System32,必須先切到專案根
Set-Location $root
$py = Join-Path $root '.venv\Scripts\python.exe'
$script = Join-Path $root ('scripts\' + $Target)
$logDir = Join-Path $root 'data\liquidations'
New-Item -ItemType Directory -Force $logDir | Out-Null
$log = Join-Path $logDir $LogName

# 統一 UTF-8,避免中文輸出在 PS 5.1 轉向時變亂碼
$env:PYTHONIOENCODING = 'utf-8'
try { [Console]::OutputEncoding = [Text.UTF8Encoding]::new() } catch {}

while ($true) {
    # 已有同目標錄製器在跑(例如手動起了一份)就不重複起
    $pattern = [regex]::Escape($Target)
    $running = Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" |
        Where-Object { $_.CommandLine -match $pattern }
    if (-not $running) {
        $ts = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
        Add-Content -Encoding UTF8 $log "[$ts daemon] starting $Target"
        # 用 cmd 轉向:檔案可共享讀取(跑著時也能 tail),Python 直寫 UTF-8
        & cmd /c "`"$py`" -u `"$script`" $ExtraArgs >> `"$log`" 2>&1"
        $ts = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
        Add-Content -Encoding UTF8 $log "[$ts daemon] $Target exited, restart in 15s"
    }
    Start-Sleep -Seconds 15
}
