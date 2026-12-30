"""계약서 검토 — ① 조항 뽑기(싼 모델) → ② 조항마다 근거 찾기(search) → ③ 검토(비싼 모델) → ④ 검사·한 번 고쳐 쓰기(pipeline.generate) → ⑤ 출처 풀이.
프롬프트는 질문 답변과 따로 관리한다: brain/prompts/review_extract_vN.txt · review_vN.txt (REVIEW_PROMPT_VERSION, 기본 v1)."""
import os
import re
from datetime import date

from . import config, llm, pipeline
from .sources import card

REVIEW_VERSION = os.environ.get("REVIEW_PROMPT_VERSION", "v3")
MAX_CONTRACT = 15000            # 조항 뽑기에 넣는 계약서 글자 수
MAX_CARDS = 18
# 임차인에게 불리한 약정은 효력이 없다 — 계약서 검토의 기준이 되는 조문이라 검색과 상관없이 늘 넣는다
STRICT = {"주택": ("주택임대차보호법", "제10조"), "상가": ("상가건물 임대차보호법", "제15조")}
NOT_CONTRACT = "올려 주신 문서는 주택·상가 임대차 계약서로 보이지 않습니다. 이 기능은 임대차 계약서의 조항만 검토합니다."
# Open WebUI 는 첨부 파일을 RAG 틀(<context><source …>본문</source></context>)에 담아 사용자 글 앞에 붙인다 (0.12.3 utils/middleware.py)
SOURCE = re.compile(r'<source\b([^>]*)>(.*?)</source>', re.S)


def split_attached(text):
    """Open WebUI 사용자 글 → ([(파일 이름, 본문)], 사용자가 실제로 쓴 말). 첨부가 없으면 ([], text)."""
    if "<context>" not in text or "</context>" not in text:
        return [], text
    ctx, _, query = text.rpartition("</context>")
    docs = []
    for attrs, body in SOURCE.findall(ctx):
        name = re.search(r'name="([^"]*)"', attrs)
        docs.append((name.group(1) if name else "첨부", body.strip()))
    return docs, query.strip()


def looks_like_contract(text):
    """첨부 없이 계약서를 그대로 붙여 넣은 글 (휴대폰에서 흔하다)."""
    return len(text) > 400 and "임대인" in text and "임차인" in text


def _strict_cards(idx, housing):
    names = [STRICT[housing]] if housing in STRICT else list(STRICT.values())
    out = []
    for law_name, no in names:
        for law_id, v in idx.current.items():
            k = idx.by_no.get((law_id, no))
            if v["law_name"] == law_name and k:
                out.append(card(idx, "law", k))
    return [c for c in out if c]


def prepare(idx, contract, request=""):
    """조항을 뽑고 조항마다 근거를 찾는다. 화면이 근거를 검토보다 먼저 보이도록 검토 전에 돌려준다."""
    user = f"[요청]\n{request or '계약서 검토'}\n\n[계약서]\n{contract[:MAX_CONTRACT]}"
    ex = llm.chat_json(config.REFINE_MODEL, pipeline.prompt("review_extract", REVIEW_VERSION), user, effort=config.REFINE_EFFORT) or {}
    housing = ex.get("housing", "모름")
    cards = _strict_cards(idx, housing)
    have = {(c["kind"], c["key"]) for c in cards}
    clauses = []
    for cl in ex.get("clauses", [])[:8]:
        found = pipeline.gather(idx, f"{cl.get('topic', '')} {cl.get('text', '')[:200]}", cl.get("keywords", []), housing)
        mine = [c for c in found if c["kind"] == "law"][:3] + [c for c in found if c["kind"] != "law"][:1]
        for c in mine:
            if (c["kind"], c["key"]) not in have and len(cards) < MAX_CARDS:
                cards.append(c)
                have.add((c["kind"], c["key"]))
        clauses.append(dict(cl, tags=[pipeline.tag_of(c) for c in mine if (c["kind"], c["key"]) in have]))
    return {"is_contract": ex.get("is_contract", True), "housing": housing, "facts": ex.get("facts", {}),
            "clauses": clauses, "missing": ex.get("missing", [])[:3], "cards": cards}


def _ignore(p):
    """검토 모양에서 태그가 없어도 되는 줄: ⚪ 한 문장, 계약서 원문 인용(>)."""
    return "판단할 근거가 없습니다" in p or p.startswith('근거 태그가 없는 문장: ">')


def write(prep, contract):
    cards = prep["cards"]
    if not cards:
        return {"verdict": "NO_GROUNDS", "answer": "수집한 법령·판례에서 이 계약서 조항들의 근거를 찾지 못했습니다.", "cited": [], "problems": []}
    facts = prep["facts"]
    user = (f"[오늘] {date.today():%Y-%m-%d}\n\n[계약 정보]\n구분: {prep['housing']}\n"
            + "\n".join(f"{k}: {v}" for k, v in facts.items() if v)
            + "\n\n[조항]\n" + "\n".join(f"{i}. 원문: {c.get('text', '')}\n   쟁점: {c.get('topic', '')}\n   근거: {' '.join(c['tags']) or '없음'}"
                                        for i, c in enumerate(prep["clauses"], 1))
            + ("\n\n[빠진 항목]\n" + "\n".join(f"- {m}" for m in prep["missing"]) if prep["missing"] else "")
            + f"\n\n[근거]\n{pipeline.evidence_text(cards)}")
    out, problems, tries = pipeline.generate(pipeline.prompt("review", REVIEW_VERSION), user, cards,
                                             extra=contract[:MAX_CONTRACT], ignore=_ignore)
    body, cited, rest, order = pipeline.resolve_tags(out.get("answer", ""), cards, fixed=True)
    verdict = out.get("verdict", "NO_GROUNDS")
    if verdict == "INFERRED" and not cited:
        verdict, body = "NO_GROUNDS", "근거를 단 검토를 만들지 못했습니다. 위 근거 목록을 직접 확인해 주세요."
    return {"verdict": verdict, "answer": body, "cited": cited, "rest": rest, "items": out.get("items", []),
            "followups": out.get("followups", [])[:3], "problems": problems, "tries": tries}
