"""질문 하나의 흐름 (빌드설계 1-2 를 줄인 것): ① 재정제(싼 모델) → ② 근거(search) → ③ 판정·답변(비싼 모델) → ④ 검사·한 번 고쳐 쓰기 → ⑤ 출처 풀이(코드).
LLM 이 꺼져 있거나 실패하면 ①③ 을 건너뛰고 근거 카드만 낸다. 프롬프트는 brain/prompts/<이름>_<버전>.txt (PROMPT_VERSION, 기본 v7 — 없는 이름은 아래 버전)."""
import os
import re
from datetime import date

from . import config, llm, rules
from .sources import card, changed

PROMPT_DIR = config.ROOT / "brain" / "prompts"
PROMPT_VERSION = os.environ.get("PROMPT_VERSION", "v7")     # 답변 v7(11-13 출력 순서), 재정제·검토는 v7 파일이 없어 v6·v3 를 쓴다


def prompt(name, version=None):
    """버전 파일이 없으면 그 아래 버전 중 가장 높은 것 (재정제·답변 버전이 따로 오를 수 있다)."""
    v = int((version or PROMPT_VERSION).lstrip("v"))
    for k in range(v, 0, -1):
        f = PROMPT_DIR / f"{name}_v{k}.txt"
        if f.exists():
            return HEADER.sub("", f.read_text(encoding="utf-8"), count=1)
    raise FileNotFoundError(f"{name}_{version}")


# 프롬프트 파일 맨 위 [… 프롬프트 vN — 변경 이력 …] 은 사람이 읽는 주석이다. 모델에는 보내지 않는다 (11-13: 매 호출 수백 자 낭비)
HEADER = re.compile(r"\A\[[^\n]*v\d+[\s\S]*?\]\n\s*\n")


# 조문 키는 "법령id|조문키" 라 | 를 품는다 → 숫자|숫자 를 먼저 키로 잡고, 그 뒤 | 는 이름표로 본다
TAG = re.compile(r"\[\[(case|law|interp):(\d+\|\d+|[^\]|]+)(?:\|[^\]]*)?\]\]")
VERDICTS = ("DIRECT", "INFERRED", "NO_GROUNDS")
# 소송 결과 예측·행동 지시 (정보 제공 범위를 넘는 말 — 답변 프롬프트 절대 규칙 7)
ADVICE = re.compile(r"(승소|패소)(할|하실|합니다|하게)|이길 수 있|(소송|고소|신청)(을|를)? ?(제기|진행|하)(하)?(세요|십시오)")
NUM = re.compile(r"\d+(?:[.,]\d+)*")
# 시점 질문("곧 바뀌는", "개정", "시행예정") — BM25 는 시간을 모른다(10-30 평가 q19) → 시행예정 조문을 따로 넣는다
TIMELINE = re.compile(r"개정|시행\s*예정|시행되는|바뀌|바뀐|달라지|언제부터|유예")
OUT_OF_SCOPE = ("이 서비스는 부동산 법령과 판례만 다룹니다. 이 질문은 다루는 자료 밖이라 답하지 않습니다. "
                "부동산(임대차·중개수수료·관리비·청약·등기·경매·부동산 세금)에 관한 질문을 해 주세요.")
# 재정제 scope "guide" — 서비스 사용법 질문 (10-30 휴대폰 시험: "니 기능을 안내해줘" 가 범위 밖으로 잘림)
GUIDE = ("**부동산 법령·판례를 찾아 근거와 함께 설명합니다.**\n\n"
         "- **질문**: 전세·월세 보증금, 계약 갱신, 대항력·확정일자, 상가 권리금, 전세사기, 중개수수료, 아파트 관리비, 청약, 등기, 경매 배당, 부동산 세금 등을 물어보세요.\n"
         "- **근거 먼저**: 찾은 조문·판례 목록을 먼저 보여 주고, 답의 문장마다 그 근거 번호를 붙입니다. 시행 예정인 개정 조문도 함께 알려 줍니다.\n"
         "- **되묻기**: 주택인지 상가인지처럼 답이 갈리는 정보가 없으면 먼저 묻습니다. 번호(1, 2…)를 입력하거나 추천을 눌러 고르세요.\n"
         "- **계약서 검토**: 계약서 파일(PDF·워드·텍스트)을 첨부하거나 계약서 글을 붙여 넣고 \"검토해줘\" 라고 쓰면, 조항마다 🔴 효력 문제 / 🟠 확인 필요 / 🟢 문제 없음 / ⚪ 근거 없음으로 정리합니다.\n\n"
         "법령·판례 정보 제공이며 법률 자문이 아닙니다.")


def scope_reply(r):
    """재정제 결과가 범위 밖·사용법이면 보낼 안내문, 아니면 None. 안내문이면 검색·답변을 부르지 않는다 (/api/ask·Open WebUI·평가가 같이 쓴다)."""
    return {"out": OUT_OF_SCOPE, "guide": GUIDE}.get(r.get("scope"))


def refine(history, question, version=None, context=""):
    """history: 이번 질문의 되묻기 구간 [{"role":"user","content":처음 질문}, {"role":"assistant","content":되물음}, {"role":"user","content":답}, …]
    (마지막 사용자 답 = question 은 넣지 않는다). context: 앞에서 답이 끝난 대화 요약 — 짧은 후속 질문의 주제를 채우는 힌트.
    되묻기는 최대 MAX_REFINE_TURNS 번, 넘으면 가정을 밝히고 진행.
    REFINE_MODE=rules(기본): 규칙(brain/rules.py)이 먼저 정하고, 규칙이 못 정한 질문만 LLM 에 넘긴다 (11-13). llm: 예전처럼 늘 LLM."""
    asks = [h["content"] for h in history if h.get("role") == "assistant"]
    replies = [h["content"] for h in history if h.get("role") == "user"][1:] + [question]
    first = history[0]["content"] if history else question
    if config.REFINE_MODE == "rules":
        r = rules.refine(first, replies if asks else [], context, limit=bool(asks))     # 규칙은 한 번만 되묻는다
        if r and r["status"] == "NEED_INFO":
            return {k: r[k] for k in ("status", "ask", "options", "missing", "by")}
        if r:
            return r
    if not config.LLM_ON:
        return {"status": "COMPLETE", "scope": "in", "question": question, "keywords": [], "assumptions": [], "llm": False}
    user = f"[오늘] {date.today():%Y-%m-%d}\n\n"
    if context:
        user += f"[이전 대화] — 앞에서 이미 답한 대화. 주제를 알려 주는 힌트일 뿐 근거가 아니다\n{context}\n\n"
    user += f"[처음 질문]\n{first}"
    if asks:
        user += "\n\n[지금까지의 되물음과 사용자의 답] — 이미 확인된 사실. 같은 것을 다시 묻지 않는다\n" + "\n".join(
            f"{i + 1}. 되물음: {a} → 답: {r}" for i, (a, r) in enumerate(zip(asks, replies)))
    if len(asks) >= config.MAX_REFINE_TURNS:
        user += "\n\n되묻기 한도 도달"
    asked = len(asks)
    question = first if asks else question
    try:
        out = llm.chat_json(config.REFINE_MODEL, prompt("refine", version), user, effort=config.REFINE_EFFORT) or {}
    except llm.LLMError as e:                    # 재정제가 실패해도 검색은 원 질문으로 이어 간다
        return {"status": "COMPLETE", "scope": "in", "question": question, "keywords": [], "assumptions": [], "llm_error": str(e)[:120]}
    if out.get("status") == "NEED_INFO" and asked < config.MAX_REFINE_TURNS:
        return {"status": "NEED_INFO", "ask": out.get("ask", ""), "options": out.get("options", [])[:4], "missing": out.get("missing", "")}
    return {"status": "COMPLETE", "scope": out.get("scope") if out.get("scope") in ("out", "guide") else "in", "question": out.get("question") or question,
            "keywords": out.get("keywords", [])[:8], "housing": out.get("housing", "모름"), "assumptions": out.get("assumptions", [])[:3]}


def gather(idx, question, keywords, housing="모름"):
    hits = idx.search(question, keywords, timeline=bool(TIMELINE.search(question + " " + " ".join(keywords))), housing=housing)
    cards = []
    for kind in ("law", "case", "interp"):
        for key, score in hits[kind]:
            c = card(idx, kind, key)
            if c:
                c["score"] = score
                cards.append(c)
    # 상위 조문이 가리키는 같은 법 조문을 바로 뒤에 붙인다 (QA a01: 제6조의3 "제6조제1항 전단의 기간" — 제6조가 없어 기간을 못 답함)
    have = {c["key"] for c in cards if c["kind"] == "law"}
    laws = [c for c in cards if c["kind"] == "law"]
    extra = []
    for c in laws[:3]:
        for k in idx.refs(c["key"], c["versions"][0]["body"])[:2]:
            if k not in have and len(extra) < 3:
                rc = card(idx, "law", k)
                if rc:
                    rc["score"], rc["via"] = 0, c["title"]
                    extra.append(rc)
                    have.add(k)
    # 검색어가 그 법의 정의 조문에 '"1세대"란' 처럼 정의돼 있으면 정의 조문을 붙인다 (10-30 평가 w02: 1세대 정의 = 소득세법 제88조 제6호.
    # 긴 정의 조문은 길이 감점으로 검색에서 밀린다). 시행령·시행규칙이면 상위 법의 정의 조문
    names = {re.sub(r" (시행령|시행규칙)$", "", idx.current[c["key"].split("|")[0]]["law_name"]) for c in laws[:4]} | set(keywords)
    words = set(keywords) | {w for k in keywords for w in k.split() if len(w) > 1}      # "1세대 1주택" → "1세대" 도 (재정제 검색어가 매번 다르다)
    for law_id, v in idx.current.items():
        if v["law_name"] not in names:
            continue
        for k, body in idx.defs.get(law_id, []):
            if k not in have and len(extra) < 4 and any(f'"{w}"란' in body or f'"{w}"이란' in body for w in words):
                dc = card(idx, "law", k)
                dc["score"], dc["via"] = 0, "정의"
                extra.append(dc)
                have.add(k)
    return laws + extra + [c for c in cards if c["kind"] != "law"]


def tag_of(c):
    return f"[[{c['kind']}:{c['key']}]]"


def body_text(versions, i):
    """LLM 에 보낼 조문 본문. 1,500자가 넘는 시행예정 본문은 앞부분이 아니라 바로 앞 판과 다른 줄을 보낸다 (12-25: 바뀐 곳이 뒤에 있으면 못 봤다)."""
    body = versions[i]["body"]
    if i == 0 or len(body) <= 1500:
        return body[:1500]
    gone, new = changed(versions[i - 1]["body"], body)
    return ("(긴 조문이라 바로 앞 판과 다른 줄만)"
            + ("\n  바뀌기 전: " + "\n".join(gone)[:1500] if gone else "") + ("\n  바뀐 뒤: " + "\n".join(new)[:1500] if new else ""))


def evidence_text(cards):
    parts = []
    for c in cards:
        if c["kind"] == "law":
            vs = "\n".join(f"  ({v['status']} · {v['efyd']} 시행 · {v['promulgated']} 공포{' · D-%d' % v['dday'] if v['dday'] else ''}) {body_text(c['versions'], i)}"
                           for i, v in enumerate(c["versions"]))
            parts.append(f"{tag_of(c)} 조문 · {c['title']}\n{vs}")
        elif c["kind"] == "case":
            parts.append(f"{tag_of(c)} 판례 · {c['title']} ({c['date']})\n  판시사항: {c['holdings'][:800]}\n  판결요지: {c['quote']}")
        else:
            parts.append(f"{tag_of(c)} 법령해석례 · {c['title']} ({c['date']})\n  질의: {c['question'][:500]}\n  회답: {c['quote']}")
    return "\n\n".join(parts)


def sentences(md):
    """답의 검사 단위: 목록 항목·문단을 문장으로 쪼갠다. 소제목 줄은 뺀다."""
    out = []
    for line in md.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or re.fullmatch(r"\*\*[^*]+\*\*:?", s):
            continue
        s = re.sub(r"^[-*]\s+", "", s)
        out += [x.strip() for x in re.split(r"(?<=[.?!])\s+(?=[^\[])", s) if x.strip()]
    return out


def evidence_numbers(cards, extra="", today=None):
    """답에 써도 되는 숫자 집합. today 는 시험에서 날짜를 고정할 때 넣는다 (11-02: 오늘 날짜 숫자가 테스트 숫자와 겹쳐 실패)."""
    ev = set(NUM.findall(evidence_text(cards) + " " + extra))     # 부분 문자열이 아니라 숫자 단위로 비교 ("2026.01.02" 안의 "2" 는 근거가 아니다)
    t = today or date.today()                        # 입력의 [오늘] 도 근거다 ("2026년 10월 30일 현재" — 평가 q19)
    ev |= {str(t.year), str(t.month), str(t.day), f"{t.month:02d}", f"{t.day:02d}"}
    for c in cards:                                  # 판례 선고일 "2019.07.25" → "2019년 7월 25일" (검토 평가 k02). 조문 공포일은 쪼개지 않는다
        for y, m, d in re.findall(r"(\d{4})\.(\d{1,2})\.(\d{1,2})", c.get("date", "") if c["kind"] != "law" else ""):
            ev |= {y, str(int(m)), str(int(d))}
    return ev


def check(out, cards, assumptions=(), extra="", today=None):
    """프롬프트 규칙을 코드로 검사한다. 돌려주는 것은 고쳐 쓰기에 그대로 넣을 문제 목록.
    extra: 근거 말고도 숫자의 출처가 되는 입력 (계약서 검토의 계약서 본문 — 보증금·기간은 계약서에 있다)."""
    problems = []
    verdict = out.get("verdict")
    ans = out.get("answer") or ""
    if verdict not in VERDICTS:
        problems.append(f"verdict 는 {'/'.join(VERDICTS)} 중 하나여야 한다 (받은 값: {verdict})")
    known = {tag_of(c)[2:-2] for c in cards}
    for m in TAG.finditer(ans):
        if f"{m.group(1)}:{m.group(2).strip()}" not in known:
            problems.append(f"[근거]에 없는 태그를 썼다: {m.group(0)}")
    if verdict in ("DIRECT", "INFERRED"):
        sents = sentences(ans)
        skip_first = bool(assumptions) and sents and "가정" in sents[0]
        # "네." "아니요." 같은 응답어는 뒤 문장의 근거를 따른다 (10-30 평가 q01)
        untagged = [s for i, s in enumerate(sents) if not TAG.search(s) and not (i == 0 and skip_first) and "전문가와 상담" not in s and len(s) > 6]
        for s in untagged[:5]:
            problems.append(f"근거 태그가 없는 문장: \"{s[:60]}\"")
        ev = evidence_numbers(cards, extra, today)
        for n in set(NUM.findall(TAG.sub("", ans))):
            if n not in ev:
                problems.append(f"[근거]에 없는 숫자: {n}")
    if ADVICE.search(ans):
        problems.append("소송 결과 예측이나 행동 지시 표현을 썼다 (정보 제공만 한다)")
    return problems


def resolve_tags(text, cards, fixed=False):
    """LLM 이 쓴 태그 → 위첨자 번호. 근거에 없는 태그는 지운다.
    번호: fixed=False 면 처음 인용된 순서, True 면 근거 목록 순서(근거를 답보다 먼저 보여 줄 때 — 번호가 목록과 같아야 한다)."""
    known = {(c["kind"], c["key"]): c for c in cards}
    pos = {k: i + 1 for i, k in enumerate(known)}
    order = []

    def sub(m):
        k = (m.group(1), m.group(2).strip())
        if k not in known:
            return ""
        if k not in order:
            order.append(k)
        return f"[^{pos[k] if fixed else order.index(k) + 1}]"

    body = TAG.sub(sub, text)
    body = re.sub(r"\s+(\[\^\d+\])", r"\1", body)          # "문장 [^1]." → "문장[^1]."
    cited = [dict(known[k], n=pos[k] if fixed else i + 1) for i, k in enumerate(order)]
    rest = [c for k, c in known.items() if k not in order]
    return body, cited, rest, order


def fix_law_tags(out, cards):
    """법령 번호를 빼고 쓴 태그 [[law:0002001]] → 근거 중 그 조문 번호가 하나뿐이면 [[law:013079|0002001]] 로 채운다 (11-02 실전 e030)."""
    tail = {}
    for c in cards:
        if c["kind"] == "law" and "|" in c["key"]:
            tail.setdefault(c["key"].split("|")[1], []).append(c["key"])

    def sub(m):
        k = m.group(2).strip()
        if m.group(1) == "law" and "|" not in k and len(tail.get(k, [])) == 1:
            return m.group(0).replace(m.group(2), tail[k][0], 1)
        return m.group(0)
    if isinstance(out.get("answer"), str):
        out["answer"] = TAG.sub(sub, out["answer"])
    if isinstance(out.get("chain"), list):
        out["chain"] = [TAG.sub(sub, c) if isinstance(c, str) else c for c in out["chain"]]
    return out


def generate(sys, user, cards, assumptions=(), extra="", ignore=None):
    """비싼 모델로 쓰고 → 코드 검사 → 문제가 있으면 한 번만 고쳐 쓰게 한다 (문제를 그대로 알려 준다). 답변·계약서 검토가 같이 쓴다.
    ignore: 이 검사 문제는 고칠 거리로 치지 않는다 (검토의 "판단할 근거가 없습니다" 문장 등)."""
    def probs(o):
        return [p for p in check(o, cards, assumptions, extra) if not (ignore and ignore(p))]
    out = fix_law_tags(llm.chat_json(config.ANSWER_MODEL, sys, user, effort=config.ANSWER_EFFORT) or {}, cards)
    problems = probs(out)
    tries = 1
    if problems:
        fix = user + "\n\n[앞 답의 문제 — 이것만 고쳐서 같은 형식으로 다시 출력]\n" + "\n".join(f"- {p}" for p in problems)
        out2 = fix_law_tags(llm.chat_json(config.ANSWER_MODEL, sys, fix, effort=config.ANSWER_EFFORT) or {}, cards)
        p2 = probs(out2)
        tries = 2
        if len(p2) <= len(problems):
            out, problems = out2, p2
    return out, problems, tries


def answer(question, cards, original=None, assumptions=(), version=None, fixed=False):
    if not cards:
        return {"verdict": "NO_GROUNDS", "answer": "수집한 법령·판례에서 이 질문의 근거를 찾지 못했습니다. 질문을 바꾸거나 더 구체적으로 적어 주세요.",
                "cited": [], "rest": [], "followups": [], "problems": []}
    search_only = {"verdict": "SEARCH_ONLY", "answer": "답변 생성(LLM)이 아직 연결되지 않아 **관련 근거만** 보여 드립니다. 오른쪽 출처에서 조문과 판례를 확인하세요.",
                   "cited": [], "rest": cards, "followups": [], "problems": []}
    if not config.LLM_ON:
        return search_only
    # 긴 근거를 먼저, 질문을 맨 끝에 (11-13 프롬프트 개선 — 긴 입력에서는 질문이 끝에 있을 때 답이 낫다)
    user = (f"[오늘] {date.today():%Y-%m-%d}\n\n[근거]\n{evidence_text(cards)}\n\n"
            + (f"[가정]\n" + "\n".join(f"- {a}" for a in assumptions) + "\n\n" if assumptions else "")
            + f"[원 질문]\n{original or question}\n\n[질문]\n{question}")
    try:
        out, problems, tries = generate(prompt("answer", version), user, cards, assumptions)
    except llm.LLMError as e:                    # 키 오류·장애 때도 근거는 보인다
        return dict(search_only, llm_error=str(e)[:120])
    body, cited, rest, order = resolve_tags(out.get("answer", ""), cards, fixed=fixed)
    verdict = out.get("verdict", "NO_GROUNDS")
    if verdict in ("DIRECT", "INFERRED") and not cited:      # 태그 없는 답은 출처를 못 단다 → 거절로 돌린다 (모든 주장에 출처)
        verdict, body = "NO_GROUNDS", "근거를 단 답을 만들지 못했습니다. 오른쪽 관련 근거를 직접 확인해 주세요."
    num = {f"{c['kind']}:{c['key']}": c["n"] for c in cited}          # chain 번호도 본문과 같은 번호
    chain = [TAG.sub(lambda m: f"[{num.get(m.group(1) + ':' + m.group(2).strip(), '?')}]", c) for c in out.get("chain", [])][:8]
    notes = notices(cited, body) if verdict in ("DIRECT", "INFERRED") else []
    if notes:
        body += "\n\n## 확인할 점\n" + "\n".join(f"- {n}" for n in notes)
    return {"verdict": verdict, "answer": body, "cited": cited, "rest": rest, "followups": out.get("followups", [])[:3],
            "chain": chain, "missing": out.get("missing", [])[:3], "problems": problems, "tries": tries, "notices": notes}


def notices(cited, body):
    """답 끝 「확인할 점」 — LLM 이 아니라 코드가 데이터로 정한다 (11-13 3단계: 판단은 파이썬이).
    ① 인용한 판례가 개정 전 법령을 기준으로 판단했으면 알린다 (사용자 11-10 요구). ② 인용한 조문에 시행예정 개정이 있는데 답에 그 날짜가 없으면 알린다."""
    out = []
    for c in cited:
        if c["kind"] == "case" and c.get("old_laws"):
            laws = ", ".join(f"{o['law']} {o['no']}".strip() + (f"({o['note']})" if o["note"] else "") for o in c["old_laws"][:3])
            out.append(f"{c['title']}[^{c['n']}] 판결({c['date']})은 개정 전 법령({laws})을 기준으로 판단했습니다. "
                       "지금 조문과 다를 수 있으니 바뀐 내용을 확인해 보세요 (국가법령정보센터의 조문 연혁).")
        elif c["kind"] == "law":
            for v in c["versions"]:
                if v["status"] == "시행예정" and v["efyd"] not in body:
                    out.append(f"{c['title']}[^{c['n']}]은 {v['efyd']}부터 바뀝니다" + (f"(D-{v['dday']})" if v["dday"] else "")
                               + ". 출처의 시행예정 본문을 확인해 보세요.")
                    break
    return out
