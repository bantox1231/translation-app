# Запуск сайта. Запускается через start.bat в корне проекта.
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location $Root
$VPy = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $VPy)) {
    Write-Host 'Сначала запустите install.bat' -ForegroundColor Red
    exit 1
}

$port = 8000
Write-Host ''
Write-Host 'Запускаю сайт. Первый запуск модели занимает до минуты, потом откроется браузер.' -ForegroundColor Cyan
Write-Host "  На этом компьютере:  http://127.0.0.1:$port"
$ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
       Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } |
       Select-Object -ExpandProperty IPAddress
foreach ($ip in $ips) { Write-Host "  С телефона в той же Wi-Fi сети:  http://${ip}:$port" }
Write-Host '  Если Windows спросит про доступ для Python, разрешите для частной сети.'
Write-Host '  Не закрывайте это окно, пока показываете сайт. Остановить: Ctrl + C.'
Write-Host ''

# Открыть браузер, когда сервер начнёт отвечать.
$open = "`$ProgressPreference='SilentlyContinue'; for (`$i = 0; `$i -lt 300; `$i++) { try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:$port/ | Out-Null; Start-Process http://127.0.0.1:$port/; break } catch { Start-Sleep -Seconds 2 } }"
Start-Process powershell -WindowStyle Hidden -ArgumentList '-NoProfile', '-Command', $open

& $VPy -X utf8 -m uvicorn src.api.main:app --host 0.0.0.0 --port $port
