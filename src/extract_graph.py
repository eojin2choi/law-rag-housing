"""그래프 노드·관계 추출 (빌드 설계 3-3 ④) — 판례 1건씩 LLM 에 판시사항·판결요지·연결 조문을 주고 쟁점·법리요건·상황단계·개념 노드와 관계를 뽑는다.

결정적 간선(판례→조문 참조, 판례→판례 인용)은 normalize_part 가 이미 만들었다. 여기서는 LLM 만 할 수 있는 것만.
모든 관계에 근거 문장(evidence)이 있어야 하고, 그 문장이 입력 글에 실제로 있어야 남긴다 (매매일지 L5).

사용:
  python src/extract_graph.py --sample 30      판결요지 있는 판례 중 무작위 30건 (seed 고정). 이미 한 판례는 건너뛴다
  python src/extract_graph.py --report         결과 통계만
LLM: 지금은 로컬 Ollama (기본 gemma3:4b). 생성 LLM 이 정해지면 call_llm 만 바꾼다.
"""
import argparse
import json
import os
import random
import re
import sqlite3
import time

import httpx

from normalize_part import DB

OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = os.environ.get("EXTRACT_MODEL", "gemma3:4b")
NODE_TYPES = ("쟁점", "법리요건", "상황단계", "개념")
REL_TYPES = ("판단", "근거", "요건", "효과", "선행", "예외", "포함")
SCHEMA = """
CREATE TABLE IF NOT EXISTS extract_runs (case_id TEXT PRIMARY KEY, model TEXT, sec REAL, ok INTEGER, raw TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS entities_raw (case_id TEXT, node_type TEXT, name TEXT, description TEXT);
CREATE TABLE IF NOT EXISTS relationships_raw (case_id TEXT, src TEXT, dst TEXT, rel_type TEXT, description TEXT, evidence TEXT, evidence_ok INTEGER);
"""
PROMPT = """너는 부동산 임대차 판례에서 지식 그래프를 뽑는 도구다. 아래 [판례]만 근거로, JSON 하나만 출력한다.

노드 종류 (판례·조문 노드는 이미 있으니 만들지 않는다):
- 쟁점: 이 판결이 판단한 법적 다툼 (예: "임대인 변경 후 보증금 반환 의무자")
- 법리요건: 법적 효과가 생기는 요건 (예: "대항력 요건: 주택 인도와 주민등록")
- 상황단계: 임대차 진행 중의 시점·사건 (예: "임대차 종료", "경매 배당")
- 개념: 법률 용어 (예: "소액임차인", "최우선변제금")

관계 종류: 판단(판례→쟁점) · 근거(쟁점/법리요건→조문) · 요건(쟁점→법리요건) · 효과(법리요건→개념) · 선행(상황단계→상황단계) · 예외 · 포함
- 노드마다 id 를 n1, n2, … 로 붙인다. 관계의 from·to 는 번호로만 쓴다: 이 판례 = P, [연결 조문] = 앞의 L 번호, 새 노드 = n 번호.
- evidence 는 [판례] 글에서 **그대로 복사한** 한 문장(30~150자). 고치거나 요약하지 않는다. 근거 문장이 없으면 그 관계를 만들지 않는다.
  "판시사항"·"판결요지" 같은 칸 이름은 문장이 아니다. 그 칸 안의 문장을 복사한다.
- from·to 방향은 관계 종류에 적힌 화살표 그대로 쓴다. 같은 노드를 from·to 둘 다에 쓰지 않는다.
- 노드는 3~8개, 관계는 3~10개. name 은 일반 명사구로 짧게(사건 당사자 이름·날짜 금지).

출력 형식:
{{"nodes":[{{"id":"n1","type":"쟁점","name":"...","description":"한 문장"}}],
  "relations":[{{"from":"P","to":"n1","type":"판단","description":"한 문장","evidence":"판례 글에서 복사한 문장"}},
               {{"from":"n1","to":"L1","type":"근거","description":"한 문장","evidence":"판례 글에서 복사한 문장"}}]}}

[판례] P = {case} ({court} {decided})
판시사항: {holdings}
판결요지: {summary}

[연결 조문]
{laws}
"""


def norm(t):
    return re.sub(r"[\s\"'“”‘’·ㆍ]", "", t or "")


_STR = {"type": "string"}
# 관계 종류별 허용 방향 (from 종류, to 종류). 예외·포함은 제한 없음. 10-29 실측: 요건을 법리요건→쟁점으로 거꾸로 냈다
DIRECTION = {"판단": ({"판례"}, {"쟁점"}), "근거": ({"쟁점", "법리요건"}, {"조문"}), "요건": ({"쟁점"}, {"법리요건"}),
             "효과": ({"법리요건"}, {"개념"}), "선행": ({"상황단계"}, {"상황단계"})}
NODE_IDS = [f"n{i}" for i in range(1, 9)]


def out_schema(n_laws):
    """관계를 빼먹지 않고, 끝점은 번호(P·L1…·n1…)로만 고르게 스키마로 강제한다.
    10-29 실측: format=json 만으론 노드만 냈고, 이름으로 가리키게 하면 끝점에 "판결요지"·"쟁점" 같은 종류 이름을 썼다 (gemma3:4b)."""
    ends = {"type": "string", "enum": ["P"] + [f"L{i}" for i in range(1, n_laws + 1)] + NODE_IDS}
    return {"type": "object", "required": ["nodes", "relations"], "properties": {
        "nodes": {"type": "array", "minItems": 2, "maxItems": 8, "items": {"type": "object", "required": ["id", "type", "name", "description"],
                  "properties": {"id": {"type": "string", "enum": NODE_IDS}, "type": {"type": "string", "enum": list(NODE_TYPES)}, "name": _STR, "description": _STR}}},
        "relations": {"type": "array", "minItems": 2, "items": {"type": "object", "required": ["from", "to", "type", "description", "evidence"],
                      "properties": {"from": ends, "to": ends, "type": {"type": "string", "enum": list(REL_TYPES)}, "description": _STR, "evidence": _STR}}}}}


def call_llm(prompt, schema):
    for _ in range(2):                      # 빈 응답이 가끔 온다 (10-29 실측 1/2) → 한 번 더
        r = httpx.post(f"{OLLAMA}/api/chat", json={"model": MODEL, "messages": [{"role": "user", "content": prompt}],
                       "format": schema, "stream": False, "options": {"temperature": 0, "num_ctx": 8192}}, timeout=600)
        r.raise_for_status()
        out = r.json()["message"]["content"]
        if out.strip():
            return out
    return out


def pick(con, n):
    ids = [r[0] for r in con.execute("""SELECT case_id FROM cases WHERE length(summary) > 50
        AND case_id IN (SELECT case_id FROM case_law_refs WHERE match IN ('정확','현행대체')) ORDER BY case_id""")]
    random.Random(29).shuffle(ids)
    return ids[:n]


def run_one(con, cid):
    no, court, decided, holdings, summary = con.execute(
        "SELECT case_no, court, decided, holdings, summary FROM cases WHERE case_id=?", (cid,)).fetchone()
    laws = con.execute("""SELECT r.law_name || ' ' || r.article_no, min(a.title) FROM case_law_refs r
           LEFT JOIN articles a ON a.mst=r.mst AND a.efyd=r.efyd AND a.article_key=r.article_key
           WHERE r.case_id=? AND r.match IN ('정확','현행대체') GROUP BY 1 ORDER BY 1""", (cid,)).fetchall()[:20]
    prompt = PROMPT.format(case=no, court=court, decided=decided, holdings=holdings[:3000], summary=summary[:4000],
                           laws="\n".join(f"L{i} = {k} ({t or ''})" for i, (k, t) in enumerate(laws, 1)) or "(없음)")
    t0 = time.time()
    raw, err, ok = "", "", 0
    try:
        raw = call_llm(prompt, out_schema(len(laws)))
        out = json.loads(raw)
        src = norm(holdings + summary)
        nodes = {x["id"]: x for x in out.get("nodes", []) if x.get("type") in NODE_TYPES and x.get("name")}
        ids = {"P": f"판례 {no}", **{f"L{i}": k for i, (k, _t) in enumerate(laws, 1)}, **{i: x["name"].strip() for i, x in nodes.items()}}
        kind = {"P": "판례", **{f"L{i}": "조문" for i in range(1, len(laws) + 1)}, **{i: x["type"] for i, x in nodes.items()}}
        con.executemany("INSERT INTO entities_raw VALUES (?,?,?,?)", [(cid, x["type"], x["name"].strip(), x.get("description", "")) for x in nodes.values()])
        for r in out.get("relations", []):
            ev = r.get("evidence") or ""
            ev_ok = int(len(norm(ev)) >= 15 and norm(ev) in src)
            ends_ok = r.get("from") in ids and r.get("to") in ids and r["from"] != r["to"]
            allow = DIRECTION.get(r.get("type"))
            dir_ok = not allow or (kind.get(r.get("from")) in allow[0] and kind.get(r.get("to")) in allow[1])
            con.execute("INSERT INTO relationships_raw VALUES (?,?,?,?,?,?,?)", (cid, ids.get(r.get("from"), r.get("from")), ids.get(r.get("to"), r.get("to")),
                        r.get("type", ""), r.get("description", ""), ev, -1 if not ends_ok else -2 if not dir_ok else ev_ok))
        ok = 1
    except Exception as e:
        err = str(e)[:300]
    con.execute("INSERT OR REPLACE INTO extract_runs VALUES (?,?,?,?,?,?)", (cid, MODEL, round(time.time() - t0, 1), ok, raw, err))
    con.commit()
    return ok, time.time() - t0


def report(con):
    q = lambda s: con.execute(s).fetchall()
    print("판례", q("SELECT count(*), sum(ok), round(avg(sec),1), round(max(sec),1) FROM extract_runs"), "(건수·JSON 성공·평균초·최대초)")
    print("노드", q("SELECT node_type, count(*) FROM entities_raw GROUP BY 1 ORDER BY 2 DESC"))
    print("관계 종류", q("SELECT rel_type, count(*) FROM relationships_raw GROUP BY 1 ORDER BY 2 DESC"))
    print("관계 검증", q("SELECT CASE evidence_ok WHEN 1 THEN '근거 문장 확인' WHEN 0 THEN '근거 문장 원문에 없음' WHEN -2 THEN '방향 틀림' ELSE '끝점 없음·자기 자신' END, count(*) FROM relationships_raw GROUP BY evidence_ok"))
    print("노드 이름 중복(여러 판례에서 같은 이름)", q("SELECT name, count(DISTINCT case_id) c FROM entities_raw GROUP BY name HAVING c > 1 ORDER BY c DESC LIMIT 8"))
    print("--- 표본 (판례 1건)")
    cid = q("SELECT case_id FROM extract_runs WHERE ok=1 ORDER BY case_id LIMIT 1")
    if cid:
        cid = cid[0][0]
        print(" ", q(f"SELECT case_no, substr(summary,1,150) FROM cases WHERE case_id='{cid}'"))
        for r in q(f"SELECT node_type, name, description FROM entities_raw WHERE case_id='{cid}'"):
            print("  노드", r)
        for r in q(f"SELECT src, rel_type, dst, evidence_ok, substr(evidence,1,60) FROM relationships_raw WHERE case_id='{cid}'"):
            print("  관계", r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    if args.sample:
        done = {r[0] for r in con.execute("SELECT case_id FROM extract_runs WHERE ok=1")}
        todo = [c for c in pick(con, args.sample) if c not in done]
        print(f"{MODEL} — 할 것 {len(todo)}건 (이미 {args.sample - len(todo)}건)", flush=True)
        for i, cid in enumerate(todo, 1):
            con.execute("DELETE FROM entities_raw WHERE case_id=?", (cid,))
            con.execute("DELETE FROM relationships_raw WHERE case_id=?", (cid,))
            ok, sec = run_one(con, cid)
            print(f"  {i}/{len(todo)} {cid} {'OK' if ok else '실패'} {sec:.0f}초", flush=True)
    report(con)


if __name__ == "__main__":
    main()
