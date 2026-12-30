"""프롬프트 평가 — eval/questions.jsonl 을 실제 LLM 으로 돌려 규칙 위반을 센다. 결과는 eval/results/<버전>_<시각>.jsonl + 요약 출력.
사용 (프로젝트 루트):  python -X utf8 eval/run_eval.py --version v2            전체
                      python -X utf8 eval/run_eval.py --version v2 --only q01,q13
                      python -X utf8 eval/run_eval.py --retrieval              LLM 없이 검색 적중만
잰 것 (개발계획 1장: ① 시작 노드 적중 ② 최종 답 품질을 나눠 잰다):
  hit      기대 조문이 근거(검색 결과)에 들었나         — 검색 품질
  cite     기대 조문을 답이 인용했나                    — 답변 품질
  verdict  판정이 기대 범위 안인가 (함정 → NO_GROUNDS, 모호 → NEED_INFO)
  problems 코드 검사(check) 남은 문제: 태그 없는 문장·없는 태그·근거에 없는 숫자·소송 예측
"""
import argparse
import re
import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brain import config, llm, pipeline  # noqa: E402
from brain.search import Index  # noqa: E402

QS = ROOT / "eval" / "questions.jsonl"
OUT = ROOT / "eval" / "results"


def load(only):
    qs = [json.loads(l) for l in QS.read_text(encoding="utf-8").splitlines() if l.strip()]
    return [q for q in qs if not only or q["id"] in only]


def resolve_must_law(idx, qs):
    """["법령명", "제N조"] 기대 조문 → 조문 키 (questions3: 범위를 넓힌 법). 못 찾으면 "법령명 제N조" 문자열로 둬서 적중하지 않게 한다.
    읽을 때 한 번 바꾼다 — 11-02 까지 one() 안에서만 바꿔서 --retrieval 이 questions3 에서 TypeError 였다."""
    for q in qs:
        if q.get("must_law") and isinstance(q["must_law"][0], list):
            q["must_law"] = [next((idx.by_no[(lid, no)] for lid, v in idx.current.items() if v["law_name"] == n and (lid, no) in idx.by_no), f"{n} {no}")
                             for n, no in q["must_law"]]


def one(idx, q, version):
    t0 = time.time()
    text = q["q"]
    if q.get("options") and text.strip().isdigit():          # 화면과 같이 번호 입력 → 선택지
        text = q["options"][int(text) - 1]
    hist = list(q.get("history", []))
    r = pipeline.refine(hist, text, version=version, context=q.get("context", ""))
    asked = []
    # 되묻기 문항이 아니면, 되물을 때 선택지 1번을 고른 것으로 치고 끝까지 이어 간다 (재질문 → 최종 답 전체를 잰다)
    while r["status"] == "NEED_INFO" and q["type"] not in ("need_info",) and r.get("options") and len(asked) < 3:
        asked.append(f"{r['ask']} → {r['options'][0]}")
        if not hist:
            hist = [{"role": "user", "content": text}]
        hist = hist + [{"role": "assistant", "content": r["ask"]}]
        text = r["options"][0]
        r = pipeline.refine(hist, text, version=version, context=q.get("context", ""))
        hist = hist + [{"role": "user", "content": text}]
    hist = hist[:-1] if asked else hist                    # 마지막 사용자 답은 refine 이 question 으로 받는다
    row = {"id": q["id"], "type": q["type"], "q": q["q"], "refine": r, "asked": asked}
    if r["status"] == "NEED_INFO":
        row.update(verdict="NEED_INFO", hit=None, cite=None, problems=[])
    elif pipeline.scope_reply(r):
        row.update(verdict="NO_GROUNDS" if r["scope"] == "out" else "GUIDE", hit=None, cite=None, problems=[],
                   answer=pipeline.scope_reply(r))
    else:
        cards = pipeline.gather(idx, r["question"], r.get("keywords", []), r.get("housing", "모름"))
        keys = {c["key"] for c in cards if c["kind"] == "law"}
        a = pipeline.answer(r["question"], cards, original=hist[0]["content"] if hist else text, assumptions=r.get("assumptions", []),
                            version=version, fixed=True)
        cited = {c["key"] for c in a["cited"] if c["kind"] == "law"}
        must = q.get("must_law", [])
        row.update(verdict=a["verdict"], answer=a["answer"], chain=a.get("chain"), problems=a.get("problems", []), tries=a.get("tries"),
                   hit=all(k in keys for k in must) if must else None, cite=all(k in cited for k in must) if must else None,
                   cited=[c["title"] for c in a["cited"]], evidence=[c["title"] for c in cards], llm_error=a.get("llm_error"))
        if q.get("must_say"):
            row["say"] = all(w in a["answer"] for w in q["must_say"])
    row["verdict_ok"] = row["verdict"] in q["verdict"]
    row["sec"] = round(time.time() - t0, 1)
    return row


JUDGE = """너는 법령 답변 채점자다. [정답]은 조문 원문에서 만든 기준 답이다. [답]이 [정답]과 같은 결론·숫자·기간·요건을 말하는지 본다.
표현이 달라도 뜻이 같으면 맞다. [답]이 [정답]에 없는 내용을 더 말하는 것은 틀린 것이 아니다. 단, [정답]과 어긋나는 내용은 틀린 것이다.
JSON 하나만: {"agree": true|false, "missing": ["답에 빠진 정답의 핵심"], "wrong": ["정답과 어긋나는 답의 내용"]}"""


def score_qa(row, q):
    """QA셋 채점: ① facts — 정답의 핵심 숫자·말이 답에 그대로 있나(코드) ② judge — 정답과 뜻이 같나(싼 모델)."""
    ans = re.sub(r"\s", "", row.get("answer") or "")
    row["facts_ok"] = [f for f in q["facts"] if any(x.replace(" ", "") in ans for x in f.split("|"))]   # "끝나|종료" = 둘 중 하나
    row["facts"] = f"{len(row['facts_ok'])}/{len(q['facts'])}"
    j = llm.chat_json(config.REFINE_MODEL, JUDGE, f"[질문]\n{q['q']}\n\n[정답]\n{q['gold']}\n\n[답]\n{row.get('answer', '')}", effort="low") or {}
    row["judge"] = j
    row["qa_ok"] = bool(j.get("agree")) and len(row["facts_ok"]) == len(q["facts"])


def retrieval_only(idx, qs):
    n = h = 0
    for q in qs:
        if not q.get("must_law"):
            continue
        cards = pipeline.gather(idx, q["q"], [])
        keys = {c["key"] for c in cards if c["kind"] == "law"}
        ok = all(k in keys for k in q["must_law"])
        n += 1
        h += ok
        print(f"{q['id']} {'적중' if ok else '빗나감'}  {q['q'][:40]}  → {[c['title'][:24] for c in cards if c['kind'] == 'law']}")
    print(f"\n검색 적중 {h}/{n} (재정제 없이 원 질문만)")


def summary(rows):
    def rate(key):
        xs = [r[key] for r in rows if r.get(key) is not None]
        return f"{sum(xs)}/{len(xs)}" if xs else "-"
    clean = sum(1 for r in rows if not r.get("problems"))
    print(f"\n판정 맞음 {rate('verdict_ok')} · 검색 적중 {rate('hit')} · 기대 조문 인용 {rate('cite')} · 꼭 들어갈 말 {rate('say')} · 검사 통과 {clean}/{len(rows)}"
          + (f" · QA 정답 일치 {rate('qa_ok')}" if any("qa_ok" in r for r in rows) else ""))
    for r in rows:
        flag = "" if r["verdict_ok"] and not r.get("problems") and r.get("cite") is not False and r.get("qa_ok") is not False else "  ◀"
        qa = f" 사실={r['facts']} 판정자={'일치' if r['judge'].get('agree') else '불일치'}" if "qa_ok" in r else ""
        print(f"{r['id']} [{r['type']}] {r['verdict']}{' (되물음 ' + str(len(r['asked'])) + '번)' if r.get('asked') else ''} hit={r.get('hit')} cite={r.get('cite')} 문제={len(r.get('problems', []))}{qa} {r['sec']}초{flag}")
        for p in r.get("problems", [])[:3]:
            print(f"      - {p}")
        if "qa_ok" in r and not r["qa_ok"]:
            for k in ("missing", "wrong"):
                for p in r["judge"].get(k, [])[:2]:
                    print(f"      - {'빠짐' if k == 'missing' else '어긋남'}: {p}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default=pipeline.PROMPT_VERSION)
    ap.add_argument("--only", default="")
    ap.add_argument("--retrieval", action="store_true")
    ap.add_argument("--file", default="questions.jsonl", help="eval/ 안의 문항 파일 (questions2.jsonl, qa_set.jsonl …)")
    a = ap.parse_args()
    idx = Index()
    global QS
    QS = ROOT / "eval" / a.file
    qs = load(set(a.only.split(",")) if a.only else None)
    for q in qs:                                         # QA셋은 정답이 있는 답변 문항
        q.setdefault("type", "qa")
        q.setdefault("verdict", ["DIRECT", "INFERRED"])
    resolve_must_law(idx, qs)
    if a.retrieval:
        return retrieval_only(idx, qs)
    if not config.LLM_ON:
        sys.exit("LLM 꺼짐 — C:\\pythoncode\\.env 의 OPENAI_API_KEY 를 확인하세요")
    rows = []
    for q in qs:
        try:
            rows.append(one(idx, q, a.version))
            if q.get("gold"):
                score_qa(rows[-1], q)
        except Exception as e:
            rows.append({"id": q["id"], "type": q["type"], "q": q["q"], "verdict": "ERROR", "verdict_ok": False, "problems": [str(e)[:200]], "sec": 0})
        print(rows[-1]["id"], rows[-1]["verdict"], flush=True)
    OUT.mkdir(exist_ok=True)
    path = OUT / f"{Path(a.file).stem}_{a.version}_{config.ANSWER_MODEL}_{datetime.now():%m%d_%H%M}.jsonl"
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    summary(rows)
    print(f"\n저장: {path}")
    print(llm.cost_line())


if __name__ == "__main__":
    main()
