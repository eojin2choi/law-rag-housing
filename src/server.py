"""법령 RAG 서버 — OpenAI 호환 API. Open WebUI 에는 모델 "law-rag" 하나로 보인다.

질문 → bge-m3 임베딩 → 코사인 상위 K 조문 → (현행/시행예정 짝 추가) → Ollama LLM 답변
→ 끝에 근거 조문 목록과 시행 상태를 코드가 직접 붙인다 (LLM 이 지어내지 않게).
시행 상태는 저장하지 않고 요청 시점 날짜로 계산한다 (계획서 4-1).

실행: python -m uvicorn server:app --app-dir src --port 8000
"""
import datetime as dt
import json
import os
import pathlib
import sqlite3
import time
import urllib.request
import uuid

import numpy as np
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

ROOT = pathlib.Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "law.db"
OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434")
EMBED_MODEL = "bge-m3"
LLM_MODEL = os.environ.get("LLM_MODEL", "gemma3:4b")
TOP_K = int(os.environ.get("TOP_K", "6"))
MODEL_ID = "law-rag"

SYSTEM = """당신은 한국 법령 조문 검색 도우미입니다. 아래 [조문] 목록만 근거로 답합니다.
- 모든 주장 뒤에 [법령명 제N조] 형태로 출처를 붙입니다.
- [조문]에 답이 없으면 "수집된 법령에서 찾지 못했습니다"라고만 답하고 추측하지 않습니다.
- 조문에 "시행예정"이 붙어 있으면 시행일과 남은 기간을 함께 말하고, 현행 조문과 무엇이 달라지는지 비교합니다.
- 법률 자문이나 결론을 내리지 말고 조문이 무엇을 정하는지까지만 설명합니다.
- 한국어로 간결하게 답합니다.

오늘: {today}

[조문]
{context}"""

con = sqlite3.connect(DB, check_same_thread=False)
con.row_factory = sqlite3.Row
ROWS = [dict(r) for r in con.execute("SELECT * FROM chunks")]
EMB = np.stack([np.frombuffer(r.pop("emb"), dtype=np.float32) for r in ROWS])
PAIR = {}
for i, r in enumerate(ROWS):
    PAIR.setdefault((r["law_id"], r["article_key"]), []).append(i)

app = FastAPI()


def post(path, payload):
    req = urllib.request.Request(f"{OLLAMA}{path}", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=600)


def ymd(s):
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def status(r, today):
    ef = ymd(r["efyd"])
    if ef > today:
        pub = ymd(r["promul_date"])
        return f"시행예정 · {ef} 시행 (공포 {pub}, 유예 {(ef - pub).days}일, {(ef - today).days}일 남음)"
    return f"현행 · {ef} 시행"


def cite(r):
    return f"{r['law_name']} {r['article_no']}" + (f"({r['title']})" if r["title"] and r["kind"] == "조문" else "")


def retrieve(query):
    with post("/api/embed", {"model": EMBED_MODEL, "input": [query]}) as res:
        q = np.array(json.loads(res.read())["embeddings"][0], dtype=np.float32)
    scores = EMB @ (q / np.linalg.norm(q))
    picked = []
    for i in map(int, np.argsort(-scores)[:TOP_K]):
        pair = PAIR[(ROWS[i]["law_id"], ROWS[i]["article_key"])] if ROWS[i]["kind"] == "조문" else []
        for j in [i] + pair:          # 같은 조문의 현행·시행예정을 나란히
            if j not in picked:
                picked.append(j)
    return [(ROWS[j], float(scores[j])) for j in picked]


def last_user_text(messages):
    for m in reversed(messages):
        if m.get("role") == "user":
            c = m.get("content")
            return c if isinstance(c, str) else " ".join(p.get("text", "") for p in c if p.get("type") == "text")
    return ""


def build(messages):
    today = dt.date.today()
    hits = retrieve(last_user_text(messages))
    context = "\n\n".join(f"[{n}] [{cite(r)}] {status(r, today)}\n{r['rag_text']}" for n, (r, _) in enumerate(hits, 1))
    history = [{"role": m["role"], "content": m["content"] if isinstance(m["content"], str) else last_user_text([m])}
               for m in messages if m.get("role") in ("user", "assistant")][-6:]
    msgs = [{"role": "system", "content": SYSTEM.format(today=today, context=context)}] + history
    footer = "\n\n---\n**근거 조문** (검색 점수)\n" + "\n".join(
        f"- [{n}] {cite(r)} — {status(r, today)} `{s:.2f}`" for n, (r, s) in enumerate(hits, 1))
    return msgs, footer


def chunk(cid, text, finish=None):
    return "data: " + json.dumps({"id": cid, "object": "chat.completion.chunk", "created": int(time.time()),
                                  "model": MODEL_ID, "choices": [{"index": 0, "delta": {"content": text} if text else {},
                                                                  "finish_reason": finish}]}, ensure_ascii=False) + "\n\n"


@app.get("/v1/models")
def models():
    return {"object": "list", "data": [{"id": MODEL_ID, "object": "model", "created": 0, "owned_by": "법령_RAG"}]}


@app.post("/v1/chat/completions")
async def chat(req: Request):
    body = await req.json()
    msgs, footer = build(body.get("messages", []))
    payload = {"model": LLM_MODEL, "messages": msgs, "stream": True,
               "options": {"num_ctx": 8192, "temperature": 0.2}}
    cid = f"chatcmpl-{uuid.uuid4().hex}"

    def tokens():
        with post("/api/chat", payload) as res:
            for line in res:
                part = json.loads(line)
                if part.get("message", {}).get("content"):
                    yield part["message"]["content"]
        yield footer

    if body.get("stream"):
        def sse():
            for t in tokens():
                yield chunk(cid, t)
            yield chunk(cid, None, "stop")
            yield "data: [DONE]\n\n"
        return StreamingResponse(sse(), media_type="text/event-stream")
    return JSONResponse({"id": cid, "object": "chat.completion", "created": int(time.time()), "model": MODEL_ID,
                         "choices": [{"index": 0, "message": {"role": "assistant", "content": "".join(tokens())},
                                      "finish_reason": "stop"}]})
