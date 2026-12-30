"""여러 법에 걸친 질문 검색 분석 — LLM 없이(API 0원) 실제 검색(pipeline.gather)만 돌려, 질문에 필요한 법들이 근거 카드에 들어오는지 잰다.
사용 (프로젝트 루트):  python -X utf8 eval/run_cross.py            eval/questions_cross.jsonl 전체
                      python -X utf8 eval/run_cross.py --only x001,x031
잰 것 (법 단위 — 조문 단위 정답은 쓴 사람의 편향이 커서 쓰지 않는다):
  법 적중   기대 법(시행령·시행규칙 포함)의 조문 카드가 근거에 들었나
  글 언급   조문 카드는 없어도 판례·해석례 카드 글에 그 법 이름이 나오나 (답변 모델이 간접으로라도 볼 수 있는지)
재정제(refine)는 LLM 이라 빼고 원 질문만 넣는다 — 실제 서비스는 재정제 검색어가 더해져 이보다 나을 수 있다."""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brain import pipeline  # noqa: E402
from brain.search import Index  # noqa: E402

QS = ROOT / "eval" / "questions_cross.jsonl"
OUT = ROOT / "eval" / "results"


def base(name):
    return re.sub(r" (시행령|시행규칙)$", "", name)


def one(idx, q):
    cards = pipeline.gather(idx, q["q"], [])
    laws = [base(idx.current[c["key"].split("|")[0]]["law_name"]) for c in cards if c["kind"] == "law"]
    text = " ".join(f"{c.get('title', '')} {c.get('quote', '')}" for c in cards if c["kind"] != "law")
    hit = [l for l in q["laws"] if l in laws]
    said = [l for l in q["laws"] if l not in hit and l in text]
    return {"id": q["id"], "cat": q["cat"], "q": q["q"], "laws": q["laws"], "hit": hit, "said": said,
            "miss": [l for l in q["laws"] if l not in hit and l not in said],
            "got_laws": dict(Counter(laws)), "n": dict(Counter(c["kind"] for c in cards)),
            "cards": [c["title"] for c in cards]}


def summary(rows):
    full = sum(1 for r in rows if not r["miss"] and not r["said"])
    part = sum(1 for r in rows if r["hit"] and (r["miss"] or r["said"]))
    none = sum(1 for r in rows if not r["hit"])
    need = sum(len(r["laws"]) for r in rows)
    got = sum(len(r["hit"]) for r in rows)
    print(f"\n질문 {len(rows)}개 · 필요한 법 {need}개 중 조문 카드로 잡힘 {got} ({got / need:.0%}) · 글 언급만 {sum(len(r['said']) for r in rows)} · 못 잡음 {sum(len(r['miss']) for r in rows)}")
    print(f"질문 단위: 필요한 법 전부 조문으로 잡힘 {full} · 일부만 {part} · 하나도 못 잡음 {none}")
    multi = [r for r in rows if len(r["laws"]) >= 2]
    print(f"법 2개 이상 질문 {len(multi)}개 중 전부 잡힘 {sum(1 for r in multi if not r['miss'] and not r['said'])}")
    print("\n[분야별] 전부 잡힘 / 질문 수 · 법 적중률")
    by = defaultdict(list)
    for r in rows:
        by[r["cat"]].append(r)
    for cat, rs in by.items():
        n, h = sum(len(r["laws"]) for r in rs), sum(len(r["hit"]) for r in rs)
        print(f"  {cat:10} {sum(1 for r in rs if not r['miss'] and not r['said'])}/{len(rs)} · {h}/{n}")
    print("\n[법별] 필요했던 횟수 → 조문으로 잡힘 / 글 언급 / 못 잡음")
    need_by, hit_by, said_by = Counter(), Counter(), Counter()
    for r in rows:
        need_by.update(r["laws"]); hit_by.update(r["hit"]); said_by.update(r["said"])
    for law, n in need_by.most_common():
        print(f"  {law:32} {n:3} → {hit_by[law]:3} / {said_by[law]:2} / {n - hit_by[law] - said_by[law]:2}")
    print("\n[근거를 차지한 법] 100문항 전체 조문 카드 수")
    tot = Counter()
    for r in rows:
        tot.update(r["got_laws"])
    for law, n in tot.most_common(12):
        print(f"  {law:32} {n}")
    for r in rows:
        if r["miss"] or r["said"]:
            print(f"{r['id']} [{r['cat']}] 잡음={r['hit']} 글만={r['said']} 못잡음={r['miss']}  {r['q'][:40]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    only = set(a.only.split(",")) if a.only else None
    qs = [json.loads(l) for l in QS.read_text(encoding="utf-8").splitlines() if l.strip()]
    qs = [q for q in qs if not only or q["id"] in only]
    idx = Index()
    rows = [one(idx, q) for q in qs]
    OUT.mkdir(exist_ok=True)
    path = OUT / f"cross_{datetime.now():%m%d_%H%M}.jsonl"
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    summary(rows)
    print(f"\n저장: {path}\nAPI 비용: 0 (LLM 안 부름)")


if __name__ == "__main__":
    main()
