# 법령_RAG 범위 넓힘 1순위 판례·해석례 새벽 수집 예약 (2026-10-30). 사용자가 직접 실행한다.
#   powershell -ExecutionPolicy Bypass -File "C:\pythoncode\법령_RAG\예약_판례수집.ps1"
# 11-01 01:00, 11-02 01:00 두 번 (10-31 은 등록이 안 돼 못 돌았다) (첫날 못 끝내면 이어 받는다). 06:00 마감, 호출 3~6초 간격, law.go.kr 만 쓴다.
# 수능문제은행_야간분류(00:30, claude -p)와 겹쳐도 된다고 그 세션과 확인함. 끝나면: Unregister-ScheduledTask 법령RAG_판례수집
$action = New-ScheduledTaskAction -Execute 'C:\pythoncode\.venv\Scripts\pythonw.exe' -Argument '-X utf8 src/collect_part.py --gap 3,6 --until 06:00' -WorkingDirectory 'C:\pythoncode\법령_RAG'
$triggers = @((New-ScheduledTaskTrigger -Once -At '2026-11-01 01:00'), (New-ScheduledTaskTrigger -Once -At '2026-11-02 01:00'))
$settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 5 -Minutes 30)
Register-ScheduledTask -TaskName '법령RAG_판례수집' -Action $action -Trigger $triggers -Settings $settings -Description '법령_RAG 판례·해석례 본문 수집 (3~6초 간격, 06:00 마감). 끝나면 삭제' | Out-Null
$t = Get-ScheduledTask -TaskName '법령RAG_판례수집'
Write-Host "등록됨 — 다음 실행:" ($t | Get-ScheduledTaskInfo).NextRunTime
