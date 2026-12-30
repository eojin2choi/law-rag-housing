# 법령_RAG 앱 실행 — brain(8000) + web(3100). Ollama 를 쓰지 않는다 (사용자 2026-10-30).
# 브라우저: http://localhost:3100   처음 한 번: cd web; npm install; npm run build
# LLM: C:\pythoncode\.env 의 OPENAI_API_KEY (유효해야 재정제·답변이 켜짐, 아니면 근거만). 모델은 REFINE_MODEL / ANSWER_MODEL (기본 gpt-6-luna)
# 결제: PAYMENTS_ENABLED=1 / NEXT_PUBLIC_PAYMENTS_ENABLED=true 가 아니면 "서비스 준비 중입니다" (지금은 끈 채로 둔다)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$env:PYTHONIOENCODING = "utf-8"
$env:Path = "C:\Program Files\nodejs;" + $env:Path
Start-Process 'C:\pythoncode\.venv\Scripts\python.exe' -ArgumentList '-X', 'utf8', '-m', 'uvicorn', 'brain.main:app', '--host', '127.0.0.1', '--port', '8000' -WindowStyle Hidden
# web 은 이 PC 에서만 연다 (-H 127.0.0.1). 11-02 보안 점검: 모든 네트워크(::)에 열려 있었고 방화벽이 공용망에서 node 를 허용함.
# 시험: Get-NetTCPConnection -LocalPort 3100 -State Listen → LocalAddress 가 127.0.0.1 하나뿐이어야 한다. 휴대폰 시험은 Open WebUI(3000)·Tailscale 로.
Start-Process 'C:\Program Files\nodejs\npm.cmd' -ArgumentList 'run', 'start', '--', '-p', '3100', '-H', '127.0.0.1' -WorkingDirectory "$PSScriptRoot\web" -WindowStyle Hidden
Write-Host "brain http://127.0.0.1:8000/api/health · web http://localhost:3100"
