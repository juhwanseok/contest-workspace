# 시연용: 백엔드 서버 + Cloudflare 임시 터널을 함께 켠다.
# 실행: powershell -ExecutionPolicy Bypass -File backend\start_demo.ps1
# 끄기: 이 창에서 Ctrl+C (서버와 터널이 함께 꺼진다)
#
# 터널을 켜면 서버가 인터넷 주소(https://xxxx.trycloudflare.com)로 공개된다.
# 시연할 때만 켜고, 끝나면 바로 끈다. 주소는 켤 때마다 바뀐다.

$ErrorActionPreference = "Stop"
$backend = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $backend ".venv\Scripts\python.exe"
$cloudflared = "C:\src\cloudflared\cloudflared.exe"
$port = 8000
$log = Join-Path $env:TEMP "josim_tunnel.log"

if (-not (Test-Path $python)) { throw "백엔드 가상환경이 없습니다: $python (backend/README.md 설치 방법 참고)" }
if (-not (Test-Path $cloudflared)) { throw "cloudflared가 없습니다: $cloudflared" }

Write-Host "1) 백엔드 서버 시작 (127.0.0.1:$port)"
$server = Start-Process -FilePath $python -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$port" -WorkingDirectory $backend -PassThru -NoNewWindow

Write-Host "2) 터널 시작"
if (Test-Path $log) { Remove-Item $log -Force }
$tunnel = Start-Process -FilePath $cloudflared -ArgumentList "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:$port", "--logfile", $log -PassThru -WindowStyle Hidden

try {
    $url = $null
    for ($i = 0; $i -lt 60 -and -not $url; $i++) {
        Start-Sleep -Seconds 1
        if (Test-Path $log) {
            $m = Select-String -Path $log -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" | Select-Object -First 1
            if ($m) { $url = $m.Matches[0].Value }
        }
    }
    if (-not $url) { throw "터널 주소를 받지 못했습니다. 로그: $log" }

    Write-Host "3) 모델 미리 불러오기 (처음에는 10초쯤 걸림)"
    try {
        Invoke-RestMethod "http://127.0.0.1:$port/fish/warmup" -TimeoutSec 180 | Out-Null
        Write-Host "   준비 완료"
    } catch { Write-Host "   모델을 미리 불러오지 못했습니다. 첫 사진 판별이 느리거나 실패할 수 있어요: $($_.Exception.Message)" }

    $web = Join-Path (Split-Path -Parent $backend) "frontend\build\web\index.html"
    $hasApp = Test-Path $web
    if (-not $hasApp) { Write-Host "   (앱 화면이 없습니다. frontend 폴더에서 flutter build web 을 먼저 하세요)" }

    Write-Host ""
    Write-Host "==========================================="
    if ($hasApp) { Write-Host " 아이폰 Safari로 열 주소: $url" }
    Write-Host " 서버 확인: $url/health"
    Write-Host " API 문서:  $url/docs"
    Write-Host "==========================================="
    Write-Host "끄려면 Ctrl+C"
    Wait-Process -Id $server.Id
}
finally {
    foreach ($p in @($tunnel, $server)) { if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force } }
    Write-Host "서버와 터널을 껐습니다."
}
