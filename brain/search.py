"""근거 찾기 — LLM·벡터 없이 도는 부분. BM25(낱말 + 글자 2-gram) 로 시작 노드(판례·조문·해석례)를 찾고,
판례 → 참조조문 간선(normalize_part 가 만든 case_law_refs)으로 넓힌다. 벡터·그래프 노드(쟁점·법리요건)는 추출이 끝나면 여기에 붙인다.

조문은 법령마다 현행 버전 하나만 색인하고, 시행예정 버전은 카드에서 짝으로 보인다 (개발계획 4-1)."""
import json
import math
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from . import config

EXPECTED_Q = Path(__file__).with_name("expected_q.jsonl")
EXPQ_WEIGHT = 0.7
_WORD = re.compile(r"[0-9A-Za-z가-힣]+")
# 시행령·시행규칙 본문의 "법 제N조" = 상위 법률, "영 제N조" = 시행령 (위임 관계)
_UP = re.compile(r"(?<![가-힣])(법|영)\s?제(\d+)조(의\d+)?")


def tokens(text):
    """한국어는 조사가 붙어 낱말이 잘 안 맞는다 → 낱말 + 글자 2-gram. 빌드와 질의에 같은 함수를 쓴다 (참고사업 규칙)."""
    out = []
    for w in _WORD.findall(text or ""):
        out.append(w)
        if len(w) > 2 and re.match(r"[가-힣]", w):
            out += [w[i:i + 2] for i in range(len(w) - 1)]
        # "HUG가"·"LH에서" 처럼 영문 약칭에 조사가 붙으면 한 낱말이 돼 "HUG" 와 안 맞았다 (11-06 cross x062) → 영문 부분도 넣는다
        m = re.match(r"([A-Za-z]+)[가-힣]", w)
        if m:
            out.append(m.group(1))
    return out


class BM25:
    def __init__(self, docs, k1=1.4, b=0.75, short=()):
        """short: 길이 보정을 받지 않을 문서 번호 (예상 질문 — 짧아서 낱말 몇 개로 점수가 85까지 올라 1위를 차지했다, w09)"""
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.len = [len(d) for d in docs]
        self.avg = sum(self.len) / max(len(docs), 1)
        for i in short:
            self.len[i] = max(self.len[i], self.avg)
        df = Counter(t for d in self.tf for t in d)
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.post = defaultdict(list)
        for i, d in enumerate(self.tf):
            for t in d:
                self.post[t].append(i)

    def top(self, q, k):
        score = defaultdict(float)
        for t in set(q):
            idf = self.idf.get(t)
            if not idf:
                continue
            for i in self.post[t]:
                f = self.tf[i][t]
                score[i] += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
        return sorted(score.items(), key=lambda x: -x[1])[:k]


def civil_lease(article_no):
    """민법은 임대차 절(제618~654조)만 색인한다 (인계 10-23 결정). 다른 조문이 가족법·채권총칙 잡음으로 섞였다 (10-30 평가 q04)."""
    m = re.match(r"제(\d+)조", article_no or "")
    return bool(m) and 618 <= int(m.group(1)) <= 654


def today():
    return date.today().strftime("%Y%m%d")


class Index:
    def __init__(self, db=config.DB):
        self.con = sqlite3.connect(db, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        q = self.con.execute
        t = today()
        # 법령마다 현행 = 시행일이 오늘 이하인 것 중 최신. 없으면(전부 시행예정) 가장 이른 것
        self.current, self.future = {}, defaultdict(list)
        for law_id, rows in self._group(q("SELECT * FROM law_versions ORDER BY law_id, efyd")):
            past = [r for r in rows if r["efyd"] <= t]
            cur = past[-1] if past else rows[0]
            self.current[law_id] = cur
            self.future[law_id] = [r for r in rows if r["efyd"] > t and r["mst"] + r["efyd"] != cur["mst"] + cur["efyd"]]
        self.law_by_mst = {(r["mst"], r["efyd"]): r for r in q("SELECT * FROM law_versions")}

        self.docs = []      # (kind, key)
        self.by_no = {}     # (법령id, "제6조") → 조문 키 — 조문 안의 "제N조" 참조를 따라가는 데 쓴다
        self.defs = defaultdict(list)   # 법령id → [(조문 키, 본문)] 제목에 "정의" 가 든 조문
        texts = []
        # 예상 질문 (11-04, 세션이 조문을 읽고 직접 씀 — API 안 씀). 조문의 법률 용어와 사람들이 쓰는 말("집주인"·"전세금")을 잇는다. 답은 넣지 않는다
        expq = defaultdict(list)
        if EXPECTED_Q.exists():
            for line in EXPECTED_Q.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    e = json.loads(line)
                    expq[(e["law"], e["no"])] += e["q"]
        for law_id, v in self.current.items():
            for a in q("SELECT * FROM articles WHERE mst=? AND efyd=?", (v["mst"], v["efyd"])):
                if v["law_name"] == "민법" and not civil_lease(a["article_no"]):
                    continue
                self.docs.append(("law", f"{law_id}|{a['article_key']}"))
                # 조문 제목은 세 번 — "전세사기피해자의 요건" 같은 제목이 본문 낱말에 묻혔다 (10-30 평가 q07)
                texts.append(f"{v['law_name']} {a['article_no']} {a['title']} {a['title']} {a['title']} {a['body']}")
                # 본문에 붙이면 조문이 길어지고 "보증금" 같은 흔한 말이 늘어 다른 법 조문을 밀어냈다 (w09) → 질문마다 따로 색인, 맞으면 그 조문 점수로
                # 끝의 "~나요?" 말은 뺀다 — 짧은 문서라 "언제까지 해야 하나요" 같은 말 하나로 엉뚱한 조문이 올라왔다 (w09 → 제6조의3)
                for eq in expq.get((v["law_name"], a["article_no"]), ()):
                    self.docs.append(("expq", f"{law_id}|{a['article_key']}"))
                    texts.append(re.sub(r"\s*\S*[요까]\?*$|\?$", "", eq.strip()))
                self.by_no[(law_id, a["article_no"])] = f"{law_id}|{a['article_key']}"
                if "정의" in (a["title"] or ""):           # 법마다 정의 조문 — 검색어가 거기 정의돼 있으면 pipeline.gather 가 붙인다
                    self.defs[law_id].append((f"{law_id}|{a['article_key']}", a["body"]))
        for c in q("SELECT case_id, case_no, holdings, summary, ref_laws_raw FROM cases"):
            self.docs.append(("case", c["case_id"]))
            texts.append(f"{c['case_no']} {c['holdings']} {c['summary']} {c['ref_laws_raw']}")
        for i in q("SELECT interp_id, title, question, answer FROM interps"):
            self.docs.append(("interp", i["interp_id"]))
            texts.append(f"{i['title']} {i['question']} {i['answer']}")
        self.bm25 = BM25([tokens(x) for x in texts], short=[i for i, d in enumerate(self.docs) if d[0] == "expq"])

        # 판례 → 범위 안 조문 (법령 id 기준으로 현행 조문 키에 잇는다)
        mst2law = {r["mst"]: r["law_id"] for r in q("SELECT mst, law_id FROM law_versions")}
        self.case2law = defaultdict(set)
        self.law2case = defaultdict(set)
        for r in q("SELECT case_id, mst, article_key FROM case_law_refs WHERE match IN ('정확','현행대체')"):
            k = f"{mst2law[r['mst']]}|{r['article_key']}"
            self.case2law[r["case_id"]].add(k)
            self.law2case[k].add(r["case_id"])

    @staticmethod
    def _group(rows):
        g = defaultdict(list)
        for r in rows:
            g[r["law_id"]].append(r)
        return g.items()

    def refs(self, key, body):
        """조문 본문이 가리키는 같은 법의 다른 조문 (예: 제6조의3 "제6조제1항 전단의 기간" → 제6조). 「다른 법」 인용은 뺀다."""
        law_id = key.split("|")[0]
        text = re.sub(r"「[^」]+」\s*제\d+조(의\d+)?", "", body)           # 다른 법률의 조문
        own = re.match(r"(제\d+조(?:의\d+)?)", body or "")
        out = []
        name = self.current[law_id]["law_name"]
        if name.endswith((" 시행령", " 시행규칙")):           # 시행령 → 법, 시행규칙 → 법·영 (10-30 평가 w02: 1세대 정의는 소득세법 제88조)
            base = name.rsplit(" ", 1)[0]
            up = {"법": base, "영": base + " 시행령"}
            ids = {v["law_name"]: lid for lid, v in self.current.items()}
            for m in _UP.finditer(text):
                k = self.by_no.get((ids.get(up[m.group(1)]), f"제{m.group(2)}조{m.group(3) or ''}"))
                if k and k not in out:
                    out.append(k)
            text = _UP.sub("", text)
        for m in re.finditer(r"제(\d+)조(의\d+)?", text):
            no = f"제{m.group(1)}조{m.group(2) or ''}"
            k = self.by_no.get((law_id, no))
            if k and k != key and (not own or no != own.group(1)) and k not in out:
                out.append(k)
        return out

    def changing(self):
        """시행예정 버전에서 본문이 바뀌는 조문 키 (법령id|조문키). 시점 질문에만 쓴다."""
        if not hasattr(self, "_changing"):
            out = []
            for law_id, fvs in self.future.items():
                cur = self.current[law_id]
                now = {r["article_key"]: r["body"] for r in self.con.execute(
                    "SELECT article_key, body FROM articles WHERE mst=? AND efyd=?", (cur["mst"], cur["efyd"]))}
                for fv in fvs:
                    for r in self.con.execute("SELECT article_key, body FROM articles WHERE mst=? AND efyd=?", (fv["mst"], fv["efyd"])):
                        if r["article_key"] in now and now[r["article_key"]] != r["body"]:
                            out.append(f"{law_id}|{r['article_key']}")
            self._changing = list(dict.fromkeys(out))
        return self._changing

    def search(self, question, keywords=(), timeline=False, housing="모름"):
        """시작 노드 → 1홉 확장. 점수는 BM25 + 확장 가산(시작 판례들이 함께 가리키는 조문일수록 위로).
        timeline=True 면 질문과 겹치는 법령의 '바뀌는 조문'을 위로 올린다 (시행예정 카드가 차별점)."""
        q = tokens(question + " " + " ".join(keywords))
        # 후보는 종류별로 60개씩 (11-02 판례 2,683건으로 늘자 상위 60개 중 56개가 판례 → w09 민사집행법 제84조가 61위로 빠짐)
        per, hits = Counter(), []
        for i, s in self.bm25.top(q, 600):
            per[self.docs[i][0]] += 1
            if per[self.docs[i][0]] <= 60:
                hits.append((i, s))
        if timeline:
            text = question + " " + " ".join(keywords)
            names = {law_id for law_id, v in self.current.items() if v["law_name"].split()[0] in text}   # "전세사기피해자 지원 특별법" 처럼 줄여 불러도
            ch = [k for k in self.changing() if not names or k.split("|")[0] in names]
            pos = {d: i for i, d in enumerate(self.docs)}
            top = hits[0][1] if hits else 1.0
            hits = [(pos[("law", k)], top * 1.2) for k in ch if ("law", k) in pos][:config.TOP_ARTICLES] + hits
        if not hits:
            return {"case": [], "law": [], "interp": []}
        best = hits[0][1]
        score = defaultdict(float)
        for i, s in hits:
            kind, key = self.docs[i]
            d, w = (("law", key), EXPQ_WEIGHT) if kind == "expq" else ((kind, key), 1.0)    # 예상 질문이 맞으면 그 조문 (본문 직접 적중보다 낮게)
            score[d] = max(score[d], w * s / best)   # 시점 가산·예상 질문으로 같은 조문이 두 번 올 수 있다
        seeds = [k for k, _ in sorted(score.items(), key=lambda x: -x[1]) if k[0] == "case"][:10]
        for _, cid in seeds:
            for lk in self.case2law.get(cid, ()):
                score[("law", lk)] += 0.15 * score[("case", cid)]
        laws = [k for k, _ in sorted(score.items(), key=lambda x: -x[1]) if k[0] == "law"][:3]
        for _, lk in laws:
            for cid in self.law2case.get(lk, ()):
                if ("case", cid) in score:
                    score[("case", cid)] += 0.1 * score[("law", lk)]
        if housing in ("주택", "상가"):             # 사용자가 고른 쪽의 법을 위로 (10-30 시험: 주택을 골랐는데 상가 관리비 조문이 1위)
            other = "상가" if housing == "주택" else ("주택", "전세사기")
            for k in list(score):
                if k[0] == "law" and self.current[k[1].split("|")[0]]["law_name"].startswith(other):
                    score[k] *= 0.5
        ranked = sorted(score.items(), key=lambda x: -x[1])
        out = {"case": [], "law": [], "interp": []}
        lim = {"case": config.TOP_CASES, "law": config.TOP_ARTICLES, "interp": 2}
        for (kind, key), s in ranked:
            if len(out[kind]) < lim[kind] and s >= 0.25:
                out[kind].append((key, round(s, 3)))
        return out
