"""brain 시험 — LLM·Ollama 없이 돈다. 실행: python -m pytest tests -q (프로젝트 루트)"""
import json
import os
from datetime import datetime, timedelta

os.environ["LLM_ENABLED"] = "0"
os.environ["PAYMENTS_ENABLED"] = "0"

import pytest
from fastapi.testclient import TestClient

from brain import pipeline
from brain.main import app, idx
from brain.payments.provider import FakeProvider
from brain.payments.service import Billing, BillingError, customer_key, price

client = TestClient(app)


def events(resp):
    out = []
    for block in resp.text.strip().split("\n\n"):
        ev, data = block.split("\n", 1)
        out.append((ev[len("event: "):], json.loads(data[len("data: "):])))
    return out


# --- 검색 · 출처 ---
@pytest.mark.parametrize("q, want", [("상가 권리금 회수 방해 손해배상", "제10조의4"), ("전세사기피해자 결정", "제14조")])
def test_search_finds_article(q, want):
    r = idx.search(q)
    titles = [pipeline.card(idx, "law", k)["title"] for k, _ in r["law"]]
    assert any(want in t for t in titles), titles


def test_law_card_has_status_and_future_version():
    key = next(k for k, (kind, _) in zip([d[1] for d in idx.docs], idx.docs) if kind == "law" and k.startswith("014453|"))
    c = pipeline.card(idx, "law", key)
    assert c["versions"][0]["status"] in ("현행", "시행예정") and c["versions"][0]["efyd"]


def test_resolve_tags_drops_unknown_and_numbers_in_order():
    cards = [{"kind": "law", "key": "001248|0003001"}, {"kind": "case", "key": "9"}]
    body, cited, rest, _ = pipeline.resolve_tags("가 [[case:9]] 나 [[law:001248|0003001|주임법 제3조]] 다 [[case:없음]] 라 [[case:9]]", cards)
    assert body == "가[^1] 나[^2] 다  라[^1]"
    assert [c["key"] for c in cited] == ["9", "001248|0003001"] and rest == []


# --- API ---
def test_ask_without_llm_returns_sources_only():
    ev = events(client.post("/api/ask", json={"question": "상가 권리금 회수 방해"}))
    names = [e for e, _ in ev]
    assert names[-1] == "done" and "error" not in names
    ans = dict(ev)["answer"]
    assert ans["verdict"] == "SEARCH_ONLY"
    assert dict(ev)["sources"]["related"]


def test_ask_no_hits_is_no_grounds():
    ans = dict(events(client.post("/api/ask", json={"question": "zzqx"})))["answer"]
    assert ans["verdict"] == "NO_GROUNDS"


def test_billing_routes_not_mounted_when_disabled():
    assert client.post("/api/billing/confirm", json={}).status_code == 404
    assert client.get("/api/health").json()["payments"] is False


def test_source_404():
    assert client.get("/api/source/case/없는키").status_code == 404


# --- 결제 (가짜 PG) ---
class Clock:
    def __init__(self):
        self.t = datetime(2026, 11, 1, 9)

    def __call__(self):
        return self.t


@pytest.fixture
def bill(tmp_path):
    clock = Clock()
    return Billing(FakeProvider(), db_path=tmp_path / "b.db", now=clock), clock


def test_price_from_server_plans():
    assert price("pro", "month")[0] == 9900
    with pytest.raises(BillingError):
        price("free", "month")
    with pytest.raises(BillingError):
        price("pro", "week")


def test_customer_key_hides_user_id():
    assert "u1" not in customer_key("u1") and customer_key("u1") == customer_key("u1")


def test_subscribe_renew_cancel(bill):
    b, clock = bill
    s = b.start("u1", "pro", "month", "auth1")
    assert s["status"] == "active"
    with pytest.raises(BillingError):
        b.start("u1", "pro", "month", "auth2")
    clock.t += timedelta(days=31)
    assert b.renew_due()["renewed"] == 1
    b.cancel("u1")
    clock.t += timedelta(days=31)
    assert b.renew_due()["ended"] == 1 and b.get("u1")["status"] == "canceled"


def test_renew_failures_suspend_after_three(bill):
    b, clock = bill
    b.start("u2", "pro", "month", "a")
    clock.t += timedelta(days=31)
    for want in ("failed", "failed", "suspended"):
        b.p.fail_next = True
        assert b.renew_due()[want] == 1
    assert b.get("u2")["status"] == "canceled"


def test_webhook_idempotent(bill):
    b, _ = bill
    assert b.webhook("e1", "PAYMENT_STATUS_CHANGED", {"data": {"paymentKey": "pk"}}) == "ok"
    assert b.webhook("e1", "PAYMENT_STATUS_CHANGED", {"data": {"paymentKey": "pk"}}) == "duplicate"


def test_llm_failure_falls_back_to_sources(monkeypatch):
    from brain import config, llm

    def boom(*a, **k):
        raise llm.LLMError("401 잘못된 키")
    monkeypatch.setattr(config, "LLM_ON", True)
    monkeypatch.setattr(config, "REFINE_MODE", "llm")          # 재정제 LLM 실패 경로 (규칙 모드면 LLM 을 안 부른다)
    monkeypatch.setattr(llm, "chat", boom)
    ev = dict(events(client.post("/api/ask", json={"question": "상가 권리금 회수 방해"})))
    assert "error" not in ev
    assert ev["refine"]["llm_error"] and ev["answer"]["verdict"] == "SEARCH_ONLY" and ev["sources"]["related"]


# --- 답 검사(check) · 고쳐 쓰기 ---
LAW = {"kind": "law", "key": "001248|0003001", "title": "주택임대차보호법 제3조(대항력 등)", "quote": "",
       "versions": [{"status": "현행", "efyd": "2026.01.02", "promulgated": "2025.10.01", "body": "임차인이 주택의 인도와 주민등록을 마친 때에는 그 다음 날부터 제3자에 대하여 효력이 생긴다", "dday": None}]}


def test_check_flags_untagged_unknown_tag_number_and_advice():
    # 숫자는 날짜(1~31·월)와 겹치지 않게 — 오늘 날짜 숫자는 근거로 인정되어 11-02 에 "2" 가 통과했다
    out = {"verdict": "DIRECT", "answer": "대항력은 다음 날부터 생깁니다 [[law:001248|0003001]].\n- 보증금은 45일 안에 받습니다.\n- 없는 근거 [[case:999]].\n- 소송을 제기하세요 [[law:001248|0003001]]."}
    ps = pipeline.check(out, [LAW])
    joined = " ".join(ps)
    assert "태그가 없는 문장" in joined and "없는 태그" in joined and "숫자: 45" in joined and "행동 지시" in joined


def test_check_passes_clean_answer_and_assumption_line():
    out = {"verdict": "INFERRED", "answer": "대항력을 갖추었다고 가정하고 설명합니다.\n\n## 대항력\n- 인도와 주민등록을 마친 다음 날부터 효력이 생길 수 있습니다 [[law:001248|0003001]]."}
    assert pipeline.check(out, [LAW], assumptions=["대항력 있음"]) == []


def test_answer_repairs_once(monkeypatch):
    from brain import config, llm
    bad = {"verdict": "DIRECT", "answer": "대항력이 생깁니다."}
    good = {"verdict": "DIRECT", "answer": "대항력이 생깁니다 [[law:001248|0003001]].", "chain": ["사안 확인 [[law:001248|0003001]]"]}
    seq = iter([bad, good])
    monkeypatch.setattr(config, "LLM_ON", True)
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: next(seq))
    a = pipeline.answer("대항력", [LAW])
    assert a["tries"] == 2 and a["problems"] == [] and a["answer"] == "대항력이 생깁니다[^1]." and a["chain"] == ["사안 확인 [1]"]


def test_out_of_scope_skips_search(monkeypatch):
    from brain import config, llm
    monkeypatch.setattr(config, "LLM_ON", True)
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"status": "COMPLETE", "scope": "out", "question": "음주운전"})
    ev = dict(events(client.post("/api/ask", json={"question": "음주운전 벌금"})))
    assert ev["answer"]["verdict"] == "NO_GROUNDS" and ev["sources"]["related"] == []


def test_civil_code_only_lease_section():
    from brain.search import civil_lease
    assert civil_lease("제618조") and civil_lease("제654조") and not civil_lease("제830조") and not civil_lease("제751조")


# --- Open WebUI 입구 ---
def test_v1_models_and_chat_without_llm():
    assert client.get("/v1/models").json()["data"][0]["id"] == "law-rag"
    r = client.post("/v1/chat/completions", json={"model": "law-rag", "messages": [{"role": "user", "content": "상가 권리금 회수 방해"}]})
    text = r.json()["choices"][0]["message"]["content"]
    assert "근거" in text and "상가건물 임대차보호법" in text


def test_v1_chat_stream_and_task_passthrough(monkeypatch):
    from brain import config, llm
    monkeypatch.setattr(config, "LLM_ON", True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: '{"title": "권리금"}')
    r = client.post("/v1/chat/completions", json={"stream": True, "messages": [{"role": "user", "content": "### Task:\nGenerate a title"}]})
    assert '{\\"title\\": \\"권리금\\"}' in r.text and r.text.strip().endswith("[DONE]")


def test_segment_collects_asks_maps_number_and_context():
    from brain.main import _ask_md, _segment
    ask1 = _ask_md({"ask": "어떤 쟁점인가요?", "options": ["보증금 관련입니다", "갱신 관련입니다"]})
    ask2 = _ask_md({"ask": "어떤 건물인가요?", "options": ["주택입니다", "상가입니다"]})
    msgs = [{"role": "user", "content": "관리비가 높아요"}, {"role": "assistant", "content": "**찾은 근거 2건** — x\n\n1. a\n\n---\n\n관리비 답"},
            {"role": "user", "content": "판례는 없어?"}, {"role": "assistant", "content": ask1},
            {"role": "user", "content": "갱신 관련입니다"}, {"role": "assistant", "content": ask2}, {"role": "user", "content": "1"}]
    history, question, context = _segment(msgs)
    assert question == "주택입니다"
    assert [h["content"] for h in history] == ["판례는 없어?", "어떤 쟁점인가요?", "갱신 관련입니다", "어떤 건물인가요?"]
    assert "관리비가 높아요" in context and "찾은 근거" not in context


def test_followup_task_returns_ask_options():
    from brain.main import _ask_md, openwebui_task
    ask = _ask_md({"ask": "어떤 건물인가요?", "options": ["주택입니다", "상가입니다"]})
    task = f"### Task:\nSuggest 3-5 relevant follow-up questions\n<chat_history>\nUSER: 갱신 거절\nASSISTANT: {ask}\n</chat_history>"
    assert json.loads(openwebui_task(task)) == {"follow_ups": ["주택입니다", "상가입니다"]}


def test_refine_passes_segment_to_llm(monkeypatch):
    from brain import config, llm
    seen = {}
    monkeypatch.setattr(config, "LLM_ON", True)
    monkeypatch.setattr(config, "REFINE_MODE", "llm")
    monkeypatch.setattr(llm, "chat_json", lambda m, s, u, effort=None: seen.setdefault("u", u) and {"status": "COMPLETE", "question": "q"})
    pipeline.refine([{"role": "user", "content": "처음"}, {"role": "assistant", "content": "주택인가요?"}], "주택입니다", context="앞 대화")
    assert "[처음 질문]\n처음" in seen["u"] and "되물음: 주택인가요? → 답: 주택입니다" in seen["u"] and "앞 대화" in seen["u"]


# --- 계약서 검토 ---
OWUI_RAG = ('### Task:\nRespond to the user query using the provided context...\n\n<context>\n'
            '<source id="1" name="계약서.pdf">[특약사항] 1. 임차인은 계약갱신요구권을 행사하지 않는다.</source>\n'
            '<source id="2" name="계약서.pdf">보증금 3억원</source>\n</context>\n\n이 계약서 검토해줘')


def test_split_attached_reads_openwebui_rag_template():
    from brain import review
    docs, q = review.split_attached(OWUI_RAG)
    assert [n for n, _ in docs] == ["계약서.pdf", "계약서.pdf"] and "갱신요구권" in docs[0][1] and q == "이 계약서 검토해줘"
    assert review.split_attached("그냥 질문") == ([], "그냥 질문")
    assert review.looks_like_contract("임대인 임차인 " * 60) and not review.looks_like_contract("임대인과 임차인 갱신?")


def test_attached_contract_goes_to_review_not_task(monkeypatch):
    from brain import config, llm, review
    key = review._strict_cards(idx, "주택")[0]["key"]
    ex = {"is_contract": True, "housing": "주택", "facts": {"보증금": "3억원"},
          "clauses": [{"text": "임차인은 계약갱신요구권을 행사하지 않는다.", "topic": "갱신요구권 포기 약정", "keywords": ["계약갱신 요구"]}]}
    rv = {"verdict": "INFERRED", "answer": f"### 1. 🔴 갱신요구권 포기\n> 임차인은 계약갱신요구권을 행사하지 않는다.\n- 임차인에게 불리한 약정은 효력이 없을 수 있습니다 [[law:{key}]].",
          "items": [{"no": 1, "mark": "🔴"}]}
    seq = iter([ex, rv])
    monkeypatch.setattr(config, "LLM_ON", True)
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: next(seq))
    text = client.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": OWUI_RAG}]}).json()["choices"][0]["message"]["content"]
    assert "검토할 조항 1개" in text and "찾은 근거" in text and "🔴" in text and " [1]" in text and "저장하지 않습니다" in text


def test_check_accepts_case_decision_date():
    case = {"kind": "case", "key": "1", "title": "대법원 2019다1", "date": "2019.07.25 선고", "holdings": "", "quote": ""}
    out = {"verdict": "INFERRED", "answer": "대법원 2019년 7월 25일 판결은 그렇게 보았습니다 [[case:1]]."}
    assert pipeline.check(out, [case]) == []

# --- 범위 넓힘 (10-30): 시행령 → 상위 법 · 정의 조문 ---
def test_refs_follow_parent_law_and_definition_attached():
    from brain.search import Index  # noqa: F401  (idx 는 위에서 만든 것)
    lid = {v["law_name"]: k for k, v in idx.current.items()}
    rule = idx.by_no[(lid["공인중개사법 시행규칙"], "제20조")]
    titles = [pipeline.card(idx, "law", k)["title"] for k in idx.refs(rule, pipeline.card(idx, "law", rule)["versions"][0]["body"])]
    assert any(t.startswith("공인중개사법 제32조") for t in titles), titles
    cards = pipeline.gather(idx, "부부가 주소를 따로 두면 1세대 2주택인가", ["소득세법", "1세대 1주택", "배우자"], "주택")
    assert any(c.get("via") == "정의" and c["title"].startswith("소득세법 제88조") for c in cards)
    # 받침 있는 말은 '"빈집"이란' 으로 정의된다 (11-09 실전 e003)
    cards = pipeline.gather(idx, "빈집의 정의와 요건", ["빈집 및 소규모주택 정비에 관한 특례법", "빈집의 정의"], "주택")
    assert any(c["title"].startswith("빈집 및 소규모주택 정비에 관한 특례법 제2조") for c in cards)

def test_law_tag_without_law_id_is_filled():
    # 11-02 실전 e030: 모델이 [[law:013079|0002001]] 대신 [[law:0002001]] 로 썼다
    cards = [{"kind": "law", "key": "013079|0002001"}, {"kind": "law", "key": "011111|0003001"}]
    out = pipeline.fix_law_tags({"answer": "정의는 이렇다 [[law:0002001]].", "chain": ["[[law:0002001]]"]}, cards)
    assert out["answer"] == "정의는 이렇다 [[law:013079|0002001]]."
    assert out["chain"] == ["[[law:013079|0002001]]"]
    # 같은 조문 번호가 두 법에 있으면 고르지 않는다
    cards.append({"kind": "law", "key": "022222|0002001"})
    out = pipeline.fix_law_tags({"answer": "[[law:0002001]]"}, cards)
    assert out["answer"] == "[[law:0002001]]"


# --- 규칙 재정제 (11-13: 판단은 파이썬이) ---
@pytest.mark.parametrize("q, status, scope, housing", [
    ("갱신 거절할 수 있나요?", "NEED_INFO", "in", None),                       # 주택/상가 단서 없음 → 묻는다
    ("월세 계약하면 부동산 수수료 얼마예요?", "NEED_INFO", "in", None),           # 중개보수 대상
    ("가게 월세를 3달 밀렸어요. 바로 쫓겨나나요?", "COMPLETE", "in", "상가"),
    ("빌라 전세 사는데 집주인이 나가라고 해요", "COMPLETE", "in", "주택"),
    ("대항력이란 무엇인가요?", "COMPLETE", "in", "모름"),                        # 개념 설명은 묻지 않는다
    ("음주운전 벌금 얼마예요?", "COMPLETE", "out", "모름"),
    ("니 기능을 안내해줘", "COMPLETE", "guide", "모름"),
    ("1가구 2주택인데 상속받은 집 양도세 나와?", "COMPLETE", "in", "주택"),         # 세금이면 상속이라도 범위 안
])
def test_rules_refine_decides(q, status, scope, housing):
    from brain import rules
    r = rules.refine(q, names=[])
    assert r["status"] == status
    if status == "COMPLETE":
        assert r["scope"] == scope and r["housing"] == housing


def test_rules_refine_after_answer_and_fallback():
    from brain import rules
    r = rules.refine("갱신 거절할 수 있나요?", ["상가(가게·사무실)입니다"], names=[])
    assert r["status"] == "COMPLETE" and r["housing"] == "상가" and "상가건물 임대차보호법" in r["keywords"]
    r = rules.refine("집주인이 보증금을 안 돌려줘요", names=[])                  # "집주인" → 주택, 일상어 → 법률 용어
    assert r["housing"] == "주택" and "임대인" in r["question"] and "주택임대차보호법" in r["keywords"]
    assert rules.refine("판례는 없어?", context="질문: 관리비 공제 / 답: …", names=[]) is None     # 앞 대화에 기대는 후속 질문 → LLM
    assert rules.refine("농막 설치할 수 있나요?", names=[]) is None                 # 부동산 낱말 없음 → LLM
    # 되묻기 한도: 다시 묻지 않고 주택으로 가정한다
    r = rules.refine("갱신 거절할 수 있나요?", ["잘 모르겠어요"], limit=True, names=[])
    assert r["status"] == "COMPLETE" and r["assumptions"]


def test_pipeline_refine_uses_rules_without_llm(monkeypatch):
    from brain import config, llm
    monkeypatch.setattr(config, "LLM_ON", True)
    monkeypatch.setattr(config, "REFINE_MODE", "rules")
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("LLM 을 부르면 안 된다")))
    r = pipeline.refine([], "갱신 거절할 수 있나요?")
    assert r["status"] == "NEED_INFO" and r["options"]
    r = pipeline.refine([{"role": "user", "content": "갱신 거절할 수 있나요?"}, {"role": "assistant", "content": r["ask"]}], r["options"][0])
    assert r["status"] == "COMPLETE" and r["housing"] == "주택"


# --- 프롬프트 개선 (11-13) ---
def test_prompt_header_is_not_sent_and_v7_orders_output():
    s = pipeline.prompt("answer", "v7")
    assert s.startswith("너는") and "v6 이전 이력" not in s
    assert s.index('{"grounds"') < s.index('"verdict":"DIRECT|INFERRED|NO_GROUNDS"')
    assert pipeline.prompt("refine", "v7").startswith("너는")          # refine_v7 이 없으면 v6 를 머리 없이


def test_answer_input_puts_evidence_first_question_last(monkeypatch):
    from brain import config, llm
    seen = {}
    monkeypatch.setattr(config, "LLM_ON", True)
    monkeypatch.setattr(llm, "chat_json", lambda m, s, u, effort=None: seen.setdefault("u", u) and {"verdict": "NO_GROUNDS", "answer": "없음"})
    cards = [pipeline.card(idx, "law", next(k for kind, k in idx.docs if kind == "law" and k.startswith("001248|")))]
    pipeline.answer("정리된 질문", cards, original="원 질문")
    u = seen["u"]
    assert u.index("[근거]") < u.index("[원 질문]") < u.index("[질문]") and u.rstrip().endswith("정리된 질문")


# --- 3단계 (11-13): 답 끝 「확인할 점」은 코드가 정한다 ---
def test_notices_old_law_case_and_future_version():
    case = {"kind": "case", "key": "1", "n": 2, "title": "대법원 2010다1", "date": "2010.05.13 선고",
            "old_laws": [{"law": "주택임대차보호법", "no": "제8조", "note": "2013. 8. 13. 개정되기 전의 것"}]}
    law = {"kind": "law", "key": "001248|0003001", "n": 1, "title": "주택임대차보호법 제3조(대항력 등)",
           "versions": [{"status": "현행", "efyd": "2026.01.02", "dday": None}, {"status": "시행예정", "efyd": "2027.01.01", "dday": 49}]}
    notes = pipeline.notices([law, case], "본문")
    assert any("개정 전 법령(주택임대차보호법 제8조(2013. 8. 13. 개정되기 전의 것))" in n and "[^2]" in n for n in notes)
    assert any("2027.01.01부터 바뀝니다(D-49)" in n for n in notes)
    assert not any("2027.01.01" in n for n in pipeline.notices([law], "2027.01.01 부터 바뀝니다"))   # 답이 이미 말했으면 안 붙인다


def test_case_card_lists_old_laws():
    cid = idx.con.execute("SELECT case_id FROM case_law_refs WHERE is_old=1 AND law_name != '' LIMIT 1").fetchone()[0]
    c = pipeline.card(idx, "case", cid)
    assert c["old_laws"] and c["old_laws"][0]["law"]


# --- 12-25: 시행예정 본문 — 같은 개정은 한 번만, 긴 조문은 바뀐 줄을 보낸다 ---
def test_future_versions_do_not_repeat_same_text():
    from brain.sources import norm
    n = 0
    for law_id, fvs in idx.future.items():
        if fvs:
            for r in idx.con.execute("SELECT article_key FROM articles WHERE mst=? AND efyd=?", (idx.current[law_id]["mst"], idx.current[law_id]["efyd"])).fetchall():
                vs = pipeline.card(idx, "law", f"{law_id}|{r['article_key']}")["versions"]
                assert all(norm(a["body"]) != norm(b["body"]) for a, b in zip(vs, vs[1:]))
                n += len(vs) - 1
    assert n


def test_long_future_body_sends_changed_lines():
    old = "\n".join(f"{i}. 같은 줄 {'가' * 60}" for i in range(40))
    new = old + "\n41. 새로 생긴 줄"
    ver = {"status": "현행", "efyd": "2026.01.01", "promulgated": "2026.01.01", "dday": None}
    card = {"kind": "law", "key": "1|1", "title": "시험법 제1조", "versions": [dict(ver, body=old), dict(ver, status="시행예정", dday=9, body=new)]}
    text = pipeline.evidence_text([card])
    assert "41. 새로 생긴 줄" in text and text.count("39. 같은 줄") == 0


def test_box_line_only_difference_is_not_a_change():
    from brain.sources import changed
    assert changed("│ 서울특별시 │성동구│", "│서울특별시│ 성동구 │") == ([], [])
