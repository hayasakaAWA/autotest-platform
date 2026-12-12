[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'

# 一键启动：mock 被测服务(8899) + 后端 API(8000)
# 前端开发请另开一个终端执行：cd frontend; npm run dev

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = Join-Path $root '.venv\Scripts\python.exe'

if (-not (Test-Path $py)) {
    Write-Host "未找到虚拟环境 $py" -ForegroundColor Red
    Write-Host "请先执行：uv venv .venv --python <python.exe> 然后 uv pip install -r requirements.txt" -ForegroundColor Yellow
    exit 1
}

Write-Host "启动 mock 被测服务 http://127.0.0.1:8899 ..." -ForegroundColor Cyan
Start-Process -FilePath $py `
    -ArgumentList @((Join-Path $root 'scripts\mock_server.py'), '--port', '8899') `
    -WorkingDirectory $root -WindowStyle Minimized

Start-Sleep -Seconds 1

Write-Host "启动后端 API http://127.0.0.1:8000 （单进程，勿加 --workers）..." -ForegroundColor Cyan
$env:PYTHONPATH = Join-Path $root 'backend'
$env:PYTHONIOENCODING = 'utf-8'
Set-Location (Join-Path $root 'backend')
& $py -m uvicorn app.main:app --host 127.0.0.1 --port 8000
