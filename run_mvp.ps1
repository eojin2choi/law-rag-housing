# 법령 RAG MVP 실행 — RAG 서버(8000) + Open WebUI(3000). 브라우저: http://localhost:3000
# 처음 한 번: python src/chunk.py; python src/index.py   (data/law.db 생성)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$env:PYTHONIOENCODING = "utf-8"

if (-not (Get-Process ollama -ErrorAction SilentlyContinue)) { Start-Process ollama -ArgumentList "serve" -WindowStyle Hidden }
docker start law-rag-webui | Out-Null
Start-Process python -ArgumentList "-m uvicorn server:app --app-dir src --host 127.0.0.1 --port 8000" -NoNewWindow
Write-Host "RAG 서버 시작. Open WebUI: http://localhost:3000  (모델 law-rag)"
