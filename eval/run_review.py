"""계약서 검토 평가 — eval/contracts.jsonl (가짜 계약서)을 실제 LLM 으로 검토해 잰다. 결과는 eval/results/review_<버전>_<시각>.jsonl.
사용 (프로젝트 루트):  python -X utf8 eval/run_review.py            python -X utf8 eval/run_review.py --only k01
잰 것:
  kind     임대차 계약서 판별 (k03 근로계약서 → 검토하지 않아야 한다)
  housing  주택/상가 구분
  cite     기대 조문(강행규정·쟁점 조문)을 검토가 인용했나
  marks    문제 조항의 표시(🔴 🟠 🟢 ⚪)가 기대 범위 안인가
  problems 코드 검사 남은 문제 (태그 없는 문장·없는 태그·근거에 없는 숫자·소송 예측)
"""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brain import config, llm, review  # noqa: E402
from brain.search import Index  # noqa: E402

OUT = ROOT / "eval" / "results"


def law_key(idx, name, no):
    return next((idx.by_no[(lid, no)] for lid, v in idx.current.items() if v["law_name"] == name and (lid, no) in idx.by_no), None)


def one(idx, k):
    t0 = time.time()
    prep = review.prepare(idx, k["text"], k.get("request", ""))
    row = {"id": k["id"], "is_contract": prep["is_contract"], "housing": prep["housing"],
           "clauses": [c.get("text", "")[:40] for c in prep["clauses"]], "evidence": [c["title"] for c in prep["cards"]]}
    if k.get("not_contract"):
        row["ok"] = not prep["is_contract"]
        row["sec"] = round(time.time() - t0, 1)
        return row
    r = review.write(prep, k["text"])
    cited = {c["key"] for c in r["cited"] if c["kind"] == "law"}
    must = [law_key(idx, n, no) for n, no in k.get("must_law", [])]
    row["cite_miss"] = [f"{n} {no}" for (n, no), key in zip(k.get("must_law", []), must) if key not in cited]
    marks = {it.get("no"): it.get("mark") for it in r.get("items", [])}
    row["marks"] = []
    for e in k.get("expect", []):
        i = next((n for n, c in enumerate(prep["clauses"], 1) if e["has"] in c.get("text", "")), None)
        got = marks.get(i) if i else "조항 못 뽑음"
        row["marks"].append({"has": e["has"], "got": got, "ok": got in e["mark"]})
    row.update(verdict=r["verdict"], answer=r["answer"], problems=r["problems"], tries=r.get("tries"),
               housing_ok=prep["housing"] == k.get("housing"))
    row["ok"] = row["housing_ok"] and not row["cite_miss"] and all(m["ok"] for m in row["marks"])
    row["sec"] = round(time.time() - t0, 1)
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    if not config.LLM_ON:
        sys.exit("LLM 꺼짐 — C:\\pythoncode\\.env 의 OPENAI_API_KEY 를 확인하세요")
    idx = Index()
    ks = [json.loads(l) for l in (ROOT / "eval" / "contracts.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    ks = [k for k in ks if not a.only or k["id"] in a.only.split(",")]
    rows = []
    for k in ks:
        rows.append(one(idx, k))
        r = rows[-1]
        print(f"\n{r['id']} {'통과' if r['ok'] else '◀ 실패'} · 계약서={r['is_contract']} 구분={r['housing']} {r['sec']}초")
        if "marks" in r:
            print(f"   인용 빠짐: {r['cite_miss'] or '없음'} · 검사 문제 {len(r['problems'])}개 · 고쳐 쓰기 {r['tries']}번")
            for m in r["marks"]:
                print(f"   {'○' if m['ok'] else '×'} {m['has']} → {m['got']}")
            for p in r["problems"][:4]:
                print(f"   - {p}")
    print(f"\n통과 {sum(r['ok'] for r in rows)}/{len(rows)}")
    OUT.mkdir(exist_ok=True)
    path = OUT / f"review_{review.REVIEW_VERSION}_{config.ANSWER_MODEL}_{datetime.now():%m%d_%H%M}.jsonl"
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    print(f"저장: {path}")
    print(llm.cost_line())


if __name__ == "__main__":
    main()
