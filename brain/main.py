"""brain API (화면 전용). 실행: python -m uvicorn brain.main:app --port 8000   (프로젝트 루트에서)
SSE 이벤트: status · refine · sources · answer · done · error (본문과 출처를 다른 이벤트로 나눈다 — 빌드설계 3-2)"""
import json
import random
import re
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from . import config, llm, pipeline, review
from .search import Index
from .sources import card

app = FastAPI(title="법령_RAG brain")
idx = Index()

if config.PAYMENTS_ENABLED:                      # 결제는 만들어 두되 적용하지 않는다 (랜딩결제설계 4-3). 꺼져 있으면 경로 자체가 없다
    from .payments.router import router as billing_router
    app.include_router(billing_router)

EXAMPLES = ["집주인이 바뀌었는데 보증금은 누구에게 돌려받나요?", "상가 권리금 회수를 임대인이 방해하면 손해배상을 받을 수 있나요?",
            "전입신고 주소가 등기부와 다르면 대항력이 생기나요?", "계약갱신요구권은 몇 번까지 쓸 수 있나요?",
            "전세사기피해자로 결정되려면 어떤 요건이 필요한가요?", "묵시적 갱신이 되면 임차인은 언제든 해지할 수 있나요?"]


class Ask(BaseModel):
    question: str
    history: list[dict] = []        # 재정제 구간 대화 (무상태 — 화면이 들고 온다)
    confirm: bool = False           # 되묻기를 건너뛰고 바로 답 (화면의 "이대로 검색")


def sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/api/ask")
def ask(req: Ask):
    def run():
        try:
            yield sse("status", {"step": "refine", "llm": config.LLM_ON})
            if req.confirm:
                r = {"status": "COMPLETE", "scope": "in", "question": req.question, "keywords": [], "assumptions": []}
            else:
                r = pipeline.refine(req.history, req.question)
            yield sse("refine", r)
            if r["status"] == "NEED_INFO":
                yield sse("done", {})
                return
            md = pipeline.scope_reply(r)
            if md:   # 범위 밖·사용법은 검색·답변을 부르지 않는다 (지어낸 답 방지 + 비용)
                yield sse("answer", {"verdict": "NO_GROUNDS", "markdown": md, "followups": [], "chain": []})
                yield sse("sources", {"cited": [], "related": []})
                yield sse("done", {})
                return
            yield sse("status", {"step": "search"})
            cards = pipeline.gather(idx, r["question"], r.get("keywords", []), r.get("housing", "모름"))
            # 근거를 답보다 먼저 보낸다 (사용자 10-30). 번호 = 목록 순서 = 본문 [n]
            yield sse("sources", {"cited": [], "related": [dict(c, n=i) for i, c in enumerate(cards, 1)]})
            yield sse("status", {"step": "answer", "evidence": len(cards)})
            first = req.history[0]["content"] if req.history else req.question
            a = pipeline.answer(r["question"], cards, original=first, assumptions=r.get("assumptions", []), fixed=True)
            yield sse("answer", {"verdict": a["verdict"], "markdown": a["answer"], "followups": a["followups"], "chain": a.get("chain", [])})
            used = {(c["kind"], c["key"]) for c in a["cited"]}           # 답 뒤에는 "답에 쓴 근거 / 관련 근거" 로 나눈다. 번호는 그대로
            yield sse("sources", {"cited": a["cited"], "related": [dict(c, n=i) for i, c in enumerate(cards, 1) if (c["kind"], c["key"]) not in used]})
            yield sse("done", {})
        except llm.LLMError as e:
            yield sse("error", {"message": f"LLM 오류: {e}"})
        except Exception as e:                   # 화면이 멈추지 않게 이유를 보낸다
            yield sse("error", {"message": str(e)[:300]})

    return StreamingResponse(run(), media_type="text/event-stream")


# --- Open WebUI 용 OpenAI 호환 입구 (모델 "law-rag"). 같은 pipeline 을 쓰고, 출처는 답 끝에 코드가 목록으로 붙인다 ---
MODEL_ID = "law-rag"
ASK_MARK = "❓ "                                   # 되물음 표시 — 다음 사용자 글을 그 되물음의 답으로 본다


def _text(m):
    c = m.get("content")
    return c if isinstance(c, str) else " ".join(p.get("text", "") for p in c or [] if p.get("type") == "text")


def _badge(c):
    return "".join(f" · {v['status']} {v['efyd']} 시행" + (f" (D-{v['dday']})" if v.get("dday") else "") for v in c.get("versions", []))


def _evidence_md(cards):
    """답보다 먼저 보여 주는 근거 목록. 번호 = 본문 [n] 번호 (pipeline.answer(fixed=True))."""
    lines = [f"{i}. [{c['title']}]({c['url']}){' · ' + c['date'] if c.get('date') else ''}{_badge(c)}" for i, c in enumerate(cards, 1)]
    return f"**찾은 근거 {len(cards)}건** — 이 자료로만 답합니다\n\n" + "\n".join(lines) + "\n\n---\n\n"


def _ask_md(r):
    opts = "\n".join(f"{i}. {o}" for i, o in enumerate(r.get("options", []), 1))
    return f"{ASK_MARK}{r['ask']}\n\n{opts}\n\n번호(1, 2…)를 입력하거나 아래 추천을 눌러 고르세요. 다른 상황이면 직접 적어 주세요."


def _options(ask_text):
    return [m.group(1).strip() for m in re.finditer(r"^\d\. (.+)$", ask_text, re.M)]


def _segment(messages):
    """Open WebUI 대화 → (되묻기 구간 history, 지금 질문, 앞 대화 요약). 되물음(❓)이 이어진 만큼을 한 질문의 구간으로 본다."""
    msgs = [m for m in messages if m.get("role") in ("user", "assistant")]
    question = _text(msgs[-1]) if msgs and msgs[-1]["role"] == "user" else ""
    i = len(msgs) - 1                                   # msgs[i] = 지금 사용자 글
    pairs = []
    while i >= 2 and msgs[i - 1]["role"] == "assistant" and _text(msgs[i - 1]).startswith(ASK_MARK) and msgs[i - 2]["role"] == "user":
        pairs.insert(0, (_text(msgs[i - 2]), _text(msgs[i - 1])))
        i -= 2
    if pairs:                                           # 번호만 입력하면 그 되물음의 선택지로 바꾼다
        opts = _options(pairs[-1][1])
        if re.fullmatch(r"\s*\d\s*", question) and 0 < int(question) <= len(opts):
            question = opts[int(question) - 1]
    history = []
    for k, (u, a) in enumerate(pairs):
        history.append({"role": "user", "content": u})
        history.append({"role": "assistant", "content": a[len(ASK_MARK):].split("\n")[0]})
    # 구간 앞의 마지막 문답 = 앞 대화 (짧은 후속 질문의 주제 힌트)
    context = ""
    if i >= 2 and msgs[i - 1]["role"] == "assistant":
        prev_q = _text(msgs[i - 2]) if msgs[i - 2]["role"] == "user" else ""
        prev_a = re.sub(r"\*\*찾은 근거.*?---\n\n", "", _text(msgs[i - 1]), flags=re.S)[:400]
        context = f"질문: {prev_q}\n답(앞부분): {prev_a}"
    return history, question, context


def openwebui_stream(messages):
    """근거 목록을 먼저 보내고 답을 잇는다. 첫 바이트가 일찍 나가서 연결이 오래 비지 않는다."""
    history, question, context = _segment(messages)
    r = pipeline.refine(history, question, context=context)
    if r["status"] == "NEED_INFO":
        yield _ask_md(r)
        return
    md = pipeline.scope_reply(r)
    if md:
        yield md
        return
    cards = pipeline.gather(idx, r["question"], r.get("keywords", []), r.get("housing", "모름"))
    if not cards:
        yield "수집한 법령·판례에서 이 질문의 근거를 찾지 못했습니다."
        return
    yield _evidence_md(cards)
    a = pipeline.answer(r["question"], cards, original=history[0]["content"] if history else question,
                        assumptions=r.get("assumptions", []), fixed=True)
    yield re.sub(r"\[\^(\d+)\]", r" [\1]", a["answer"] or "")          # Open WebUI 는 각주 문법을 그리지 않는다 → [1]
    if a["verdict"] in ("DIRECT", "INFERRED"):
        yield "\n\n_이 답은 법령·판례 정보 제공이며 법률 자문이 아닙니다._"


def review_stream(contract, request=""):
    """계약서 검토: 고른 조항과 근거 목록을 먼저 보내고 검토를 잇는다."""
    if not config.LLM_ON:
        yield "계약서 검토는 답변 생성(LLM)이 연결되어야 쓸 수 있습니다."
        return
    prep = review.prepare(idx, contract, request)
    if not prep["is_contract"]:
        yield review.NOT_CONTRACT
        return
    if not prep["clauses"]:
        yield "계약서에서 확인할 조항을 찾지 못했습니다. 특약사항이 들어 있는 부분을 올려 주세요."
        return
    f = prep["facts"]
    info = " · ".join(f"{k} {v[:30]}" for k, v in f.items() if v and k in ("보증금", "차임", "기간"))
    yield (f"**검토할 조항 {len(prep['clauses'])}개** ({prep['housing']} 계약{' · ' + info if info else ''})\n\n"
           + "\n".join(f"{i}. {c.get('topic', '')}" for i, c in enumerate(prep["clauses"], 1)) + "\n\n")
    yield _evidence_md(prep["cards"])
    r = review.write(prep, contract)
    yield re.sub(r"\[\^(\d+)\]", r" [\1]", r["answer"] or "")
    if r["verdict"] == "INFERRED":
        yield "\n\n_이 검토는 법령·판례 정보 제공이며 법률 자문이 아닙니다. 계약서 내용은 저장하지 않습니다._"


def openwebui_task(task):
    """Open WebUI 배경 작업(제목·태그·후속 질문)은 검색을 타지 않는다 (MVP 교훈, 빌드설계 1-5).
    후속 질문 작업이고 마지막 답이 되물음이면, 그 선택지를 그대로 '누를 수 있는 추천'으로 돌려준다."""
    k = task.rfind(ASK_MARK.strip())
    if "follow" in task.lower() and k >= 0 and "USER:" not in task[k:].upper():
        opts = _options(task[k:])
        if opts:
            return json.dumps({"follow_ups": opts}, ensure_ascii=False)
    return llm.chat(config.REFINE_MODEL, "Follow the task instructions exactly.", task, effort=config.REFINE_EFFORT) or ""


def _chunk(cid, text, finish=None):
    return "data: " + json.dumps({"id": cid, "object": "chat.completion.chunk", "created": int(time.time()), "model": MODEL_ID,
                                  "choices": [{"index": 0, "delta": {"content": text} if text else {}, "finish_reason": finish}]},
                                 ensure_ascii=False) + "\n\n"


@app.get("/v1/models")
def v1_models():
    return {"object": "list", "data": [{"id": MODEL_ID, "object": "model", "created": 0, "owned_by": "법령_RAG"}]}


@app.post("/v1/chat/completions")
async def v1_chat(req: Request):
    body = await req.json()
    cid = f"chatcmpl-{uuid.uuid4().hex}"
    msgs = body.get("messages", [])
    last = _text(msgs[-1]) if msgs else ""

    def parts():
        try:
            docs, query = review.split_attached(last)       # 첨부 RAG 틀도 "### Task:" 로 시작한다 → 배경 작업보다 먼저 본다
            if docs:
                yield from review_stream("\n\n".join(b for _, b in docs), query)
            elif "### Task:" in last:
                yield openwebui_task(last)
            elif review.looks_like_contract(last):
                yield from review_stream(last)
            else:
                yield from openwebui_stream(msgs)
        except llm.LLMError as e:
            yield f"\n\nLLM 오류: {e}"

    if body.get("stream"):
        def gen():
            for p in parts():
                yield _chunk(cid, p)
            yield _chunk(cid, None, "stop")
            yield "data: [DONE]\n\n"
        return StreamingResponse(gen(), media_type="text/event-stream")
    return {"id": cid, "object": "chat.completion", "created": int(time.time()), "model": MODEL_ID,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "".join(parts())}, "finish_reason": "stop"}]}


class Review(BaseModel):
    text: str                       # 계약서 본문 (저장하지 않는다)
    request: str = ""


@app.post("/api/review")
def api_review(req: Review):
    if not config.LLM_ON:
        raise HTTPException(503, "LLM 꺼짐")
    prep = review.prepare(idx, req.text, req.request)
    if not prep["is_contract"]:
        return {"verdict": "NOT_CONTRACT", "markdown": review.NOT_CONTRACT, "clauses": [], "sources": []}
    r = review.write(prep, req.text) if prep["clauses"] else {"verdict": "NO_GROUNDS", "answer": "", "cited": []}
    return {"verdict": r["verdict"], "markdown": r["answer"], "clauses": prep["clauses"], "items": r.get("items", []),
            "sources": [dict(c, n=i) for i, c in enumerate(prep["cards"], 1)]}


@app.get("/api/source/{kind}/{key:path}")
def source(kind: str, key: str):
    c = card(idx, kind, key)
    if not c:
        raise HTTPException(404, "출처 없음")
    return c


@app.get("/api/suggest")
def suggest():
    return random.sample(EXAMPLES, 3)


@app.get("/api/stats")
def stats():
    q = lambda s: idx.con.execute(s).fetchone()[0]
    return {"cases": q("SELECT count(*) FROM cases"), "articles": sum(1 for k, _ in idx.docs if k == "law"),
            "interps": q("SELECT count(*) FROM interps"), "laws": len(idx.current),
            "updated": max(v["efyd"] for v in idx.current.values())}


@app.get("/api/health")
def health():
    return {"ok": True, "llm": config.LLM_ON, "refine_model": config.REFINE_MODEL, "answer_model": config.ANSWER_MODEL,
            "payments": config.PAYMENTS_ENABLED}
