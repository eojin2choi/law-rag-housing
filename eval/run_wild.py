"""무작위 실전 질문 평가 — 맞춤 문항이 아니라 밖에서 모은 질문(eval/questions_wild.jsonl)을 돌려 '어떻게 끝났나'를 센다.
사용 (프로젝트 루트):  python -X utf8 eval/run_wild.py                 무작위 40개 (--sample 0 = 전체)
                      python -X utf8 eval/run_wild.py --only e001,e002
                      python -X utf8 eval/run_wild.py --sample 20     무작위 20개 (seed 고정)
기대 답이 없으므로 판정자(싼 모델)가 결과를 네 가지로 나눈다:
  정상답변    질문에 답했고 근거가 질문과 맞다
  빗나간답변  답은 했는데 다른 것을 답했거나 근거가 질문과 안 맞다
  잘못거절    범위 안 질문인데 근거없음·범위밖으로 끝냈다 (근거관련=근거 카드에 관련 조문이 있었나 → 판단 문제 / 검색 문제)
  맞는거절    수집한 법령으로 답할 수 없는 질문을 거절했다
"""
import argparse
import json
import random
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))

from brain import config, llm, pipeline  # noqa: E402
from brain.search import Index  # noqa: E402
import run_eval  # noqa: E402

QS = ROOT / "eval" / "questions_wild.jsonl"
OUT = ROOT / "eval" / "results"

JUDGE = """너는 부동산 법령 상담 서비스의 결과 채점자다. 서비스는 [수집 법령]의 조문·관련 판례·법령해석례만 근거로 답한다.
[질문]과 서비스의 [결과]를 보고 하나로 분류한다.
- 정상답변: 질문이 묻는 것에 답했고, 인용 근거가 질문과 관련 있다.
- 빗나간답변: 답은 했지만 질문이 묻는 것과 다른 것을 답했거나, 인용 근거가 질문과 관련 없다.
- 잘못거절: [수집 법령] 안의 조문으로 답할 수 있는 질문인데 근거없음·범위밖으로 끝냈다.
- 맞는거절: [수집 법령]에 없는 법(농지법·건축물관리법 등)이나 조례·기관 내부 규정이 있어야 답할 수 있는 질문을 거절했다.
evidence_relevant: [근거 카드] 제목 중에 질문에 답할 조문이 있어 보이면 true.
JSON 하나만: {"label": "정상답변|빗나간답변|잘못거절|맞는거절", "evidence_relevant": true|false, "needed_law": "답에 필요한 법·조문(추정)", "reason": "한 문장"}"""


def judge(row, laws):
    res = f"판정: {row['verdict']}\n답: {(row.get('answer') or '')[:1500]}\n인용: {row.get('cited', [])}"
    ev = row.get("evidence") or []
    j = llm.chat_json(config.REFINE_MODEL, JUDGE, f"[수집 법령]\n{laws}\n\n[질문]\n{row['q']}\n\n[결과]\n{res}\n\n[근거 카드]\n{ev}", effort="low") or {}
    return j


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--sample", type=int, default=40)          # 기본 40개 (전체 256개는 1시간 40분·비용 큼 — 사용자 11-02). 0 = 전체
    a = ap.parse_args()
    if not config.LLM_ON:
        sys.exit("LLM 꺼짐 — C:\\pythoncode\\.env 의 OPENAI_API_KEY 를 확인하세요")
    qs = [json.loads(l) for l in QS.read_text(encoding="utf-8").splitlines() if l.strip()]
    if a.only:
        qs = [q for q in qs if q["id"] in set(a.only.split(","))]
    if a.sample:
        qs = random.Random(7).sample(qs, min(a.sample, len(qs)))
    idx = Index()
    # 민법은 임대차 절만 색인한다(search.civil_lease). "민법"이라고만 알리면 채점자가 매매 질문의 거절을 잘못거절로 센다 (e044)
    laws = ", ".join(sorted({"민법(제618조~제654조 임대차만)" if v["law_name"] == "민법" else v["law_name"] for v in idx.current.values()}))
    OUT.mkdir(exist_ok=True)
    path = OUT / f"wild_{pipeline.PROMPT_VERSION}_{config.ANSWER_MODEL}_{datetime.now():%m%d_%H%M}.jsonl"
    rows = []
    with path.open("w", encoding="utf-8") as f:                 # 한 문항씩 바로 쓴다 (길게 돌기 때문)
        for q in qs:
            q.update(type="wild", verdict=list(pipeline.VERDICTS) + ["GUIDE"])
            try:
                row = run_eval.one(idx, q, pipeline.PROMPT_VERSION)
                row["judge"] = judge(row, laws) if row["verdict"] != "GUIDE" else {"label": "정상답변", "reason": "기능 안내"}
            except Exception as e:
                row = {"id": q["id"], "q": q["q"], "verdict": "ERROR", "judge": {"label": "오류", "reason": str(e)[:200]}, "sec": 0}
            row["src"] = q["src"]
            rows.append(row)
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            print(row["id"], row["verdict"], row["judge"].get("label"), row["sec"], flush=True)
    summary(rows)
    print(f"\n저장: {path}")
    print(llm.cost_line())


def summary(rows):
    n = len(rows)
    lab = Counter(r["judge"].get("label", "?") for r in rows)
    ver = Counter(r["verdict"] for r in rows)
    print(f"\n문항 {n} · 결과 {dict(ver)}")
    print("분류 " + " · ".join(f"{k} {v} ({v * 100 // n}%)" for k, v in lab.most_common()))
    wrong = [r for r in rows if r["judge"].get("label") == "잘못거절"]
    if wrong:
        rel = sum(1 for r in wrong if r["judge"].get("evidence_relevant"))
        print(f"잘못거절 {len(wrong)} 중 근거 카드에 관련 조문 있었음 {rel} (판단 문제) / 없었음 {len(wrong) - rel} (검색 문제)")
    for k in ("잘못거절", "빗나간답변"):
        print(f"\n--- {k}")
        for r in rows:
            if r["judge"].get("label") == k:
                print(f"{r['id']} {r['verdict']} {r['q'][:50]} | 필요: {r['judge'].get('needed_law', '')[:40]} | {r['judge'].get('reason', '')[:70]}")


if __name__ == "__main__":
    main()
