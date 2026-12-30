"""파트 정규화 — data/raw/<파트>/ 원본 XML → data/<파트>.db (SQLite, 데이터 공장. 서비스용 PG 는 나중에 여기서 옮긴다).

표:
  law_versions · articles     법령 버전과 조문 (chunk.parse 그대로)
  cases                       판례 1건 1행 (판시사항·판결요지·참조조문 원문·본문)
  case_law_refs               판례 → 조문 인용. 참조조문 칸에서, 칸이 비면 본문에서 뽑는다
  case_case_refs              판례 → 판례 인용 (참조판례 칸 + 본문)
  interps                     법령해석례

조문 매칭(case_law_refs.match):
  정확       선고일에 시행되던 버전을 갖고 있고 그 버전에 조문이 있다
  현행대체   우리 범위의 법인데 선고일 버전이 없어(연혁 미수집) 현재 버전 조문에 잇는다
  조문없음   우리 범위의 법인데 그 조문 번호가 어느 버전에도 없다
  부칙       부칙 인용 — 아직 잇지 않는다
  범위밖     우리 범위가 아닌 법

사용: python src/normalize_part.py        (끝에 매칭 통계와 무작위 표본을 찍는다)
"""
import collections
import datetime as dt
import random
import re
import sqlite3
import xml.etree.ElementTree as ET

from chunk import parse as parse_law
from collect_part import DIR, LAWS, PART, RAW

DB = RAW.parent / f"{PART}.db"
SCHEMA = """
CREATE TABLE law_versions (law_id TEXT, mst TEXT, efyd TEXT, law_name TEXT, law_kind TEXT, promul_date TEXT, promul_no TEXT,
                           PRIMARY KEY (mst, efyd));
CREATE TABLE articles (mst TEXT, efyd TEXT, article_key TEXT, article_no TEXT, title TEXT, path TEXT, art_efyd TEXT, body TEXT,
                       PRIMARY KEY (mst, efyd, article_key));
CREATE TABLE cases (case_id TEXT PRIMARY KEY, case_no TEXT, court TEXT, decided TEXT, case_type TEXT, judgment_type TEXT,
                    holdings TEXT, summary TEXT, ref_laws_raw TEXT, ref_cases_raw TEXT, body TEXT);
CREATE TABLE case_law_refs (case_id TEXT, seq INTEGER, source TEXT, law_name TEXT, article_no TEXT, para TEXT, ho TEXT, mok TEXT,
                            is_old INTEGER, old_note TEXT, raw TEXT, match TEXT, mst TEXT, efyd TEXT, article_key TEXT);
CREATE TABLE case_case_refs (case_id TEXT, source TEXT, court TEXT, date TEXT, case_no TEXT, target_case_id TEXT, raw TEXT);
CREATE TABLE interps (interp_id TEXT PRIMARY KEY, title TEXT, interp_no TEXT, interp_date TEXT, agency TEXT, asker TEXT,
                      question TEXT, answer TEXT, reason TEXT);
"""
LAW_END = r"(?:법|법률|령|규칙|규정)"
ART = r"제\s*(\d+)\s*조(?:\s*의\s*(\d+))?(?:\s*제\s*(\d+)\s*항)?(?:\s*제\s*(\d+)\s*호)?(?:\s*([가-힣])\s*목)?"
OLD_NOTE = re.compile(r"\(([^()]*(?:개정되기 전|폐지되기 전)[^()]*)\)")
CASE_REF = re.compile(r"(대법원|[가-힣]+(?:고등|지방|행정|가정)법원(?:\s*[가-힣]+지원)?|[가-힣]+(?:고법|지법))\s*"
                      r"(\d{4}\s*\.\s*\d{1,2}\s*\.\s*\d{1,2})\s*\.?\s*선고\s*([0-9가-힣,\s]+?)\s*(?:\(병합\)\s*)?(?:전원합의체\s*)?(?:판결|결정)")


def key(name):
    return re.sub(r"\s+", "", name or "")


def clean(t):
    return re.sub(r"[ \t]+", " ", re.sub(r"<br\s*/?>", "\n", t or "")).strip()


def article_label(no, sub):
    return f"제{no}조" + (f"의{sub}" if sub else "")


def parse_ref_field(text):
    """참조조문 칸 → [(law_name, is_old, old_note, art, sub, para, ho, mok, raw)]. 법령명이 없는 조각은 앞 법령명을 잇는다."""
    out, law, old, note = [], None, 0, ""
    text = re.sub(r"\[\d+\]", ",", clean(text))
    text = re.sub(r"\(([가-힣])\)\s*목", r"\1목", text)
    for seg in re.split(r"[,/\n]", text):
        seg = seg.strip()
        if not seg:
            continue
        m_note = OLD_NOTE.search(seg)
        body = re.sub(r"\([^()]*\)", " ", seg).strip()
        m = re.search(ART, body)
        if not m:
            continue
        prefix = body[:m.start()].strip()
        if prefix:
            is_old = prefix.startswith("구 ") or prefix == "구"
            prefix = re.sub(r"^구\s*", "", prefix).strip()
            if key(prefix).startswith(("같은법", "동법")):            # 같은 법 / 같은 법 시행령 → 앞 법령명을 잇는다
                if not law:
                    continue
                tail = re.search(r"시행령|시행규칙", prefix)
                prefix = (re.sub(r"\s*(시행령|시행규칙)$", "", law) + " " + tail.group(0)) if tail else re.sub(r"\s*(시행령|시행규칙)$", "", law)
            if re.search(LAW_END + r"$", prefix) or "부칙" in prefix:
                law, old, note = prefix, int(is_old), (m_note.group(1) if m_note else "")
        if not law:
            continue
        for a in re.finditer(ART, body[m.start():]):
            out.append((law, old, note, *a.groups(), seg))
    return out


def parse_ref_body(text, known):
    """본문 → 같은 모양 목록. 기록하는 법령명은 known(정확한 이름 목록)뿐이다 — 아무 낱말이나 법령명으로 잡지 않게.
    다만 모르는 법의 인용도 '직전 법'으로 추적한다: "도시정비법 제52조 … 같은 법 제110조" 의 같은 법이 앞의 아는 법으로 붙지 않게."""
    names = sorted((key(n), n) for n in known)
    names.sort(key=lambda t: -len(t[0]))
    pat = re.compile(rf"(구\s+)?([가-힣ㆍ·]+(?:\s+[가-힣ㆍ·]+){{0,7}}?)\s*(\([^()]{{0,80}}\))?\s*{ART}")
    out, last = [], None
    for m in pat.finditer(clean(text)):
        raw_name = key(m.group(2))
        same = re.search(r"(같은법|동법)(시행령|시행규칙)?$", raw_name)
        if same:
            if not last:
                continue
            base = re.sub(r"\s*(시행령|시행규칙)$", "", last)
            name = base + (" " + same.group(2) if same.group(2) else "")
        else:
            name = next((n for k, n in names if raw_name.endswith(k)), None)
            if not name:
                if re.search(LAW_END + r"$", raw_name):
                    last = None                      # 모르는 법 — 뒤따르는 "같은 법" 을 버리게
                continue
            last = name
        note = m.group(3) or ""
        out.append((name, int(bool(m.group(1))), note.strip("()") if "전의 것" in note else "", *m.groups()[3:], m.group(0)))
    return out


def case_refs(text):
    out = []
    for m in CASE_REF.finditer(clean(text)):
        court, date, nos = m.group(1), re.sub(r"\s", "", m.group(2)), m.group(3)
        prefix = None
        for n in re.split(r"\s*,\s*", nos.strip()):
            full = re.match(r"^(\d{2,4}[가-힣]+)(\d+)$", n.replace(" ", ""))
            if full:
                prefix = full.group(1); out.append((court, date, full.group(0), m.group(0)))
            elif n.isdigit() and prefix:
                out.append((court, date, prefix + n, m.group(0)))
    return out


def main():
    if DB.exists():
        DB.unlink()
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)

    # 1) 법령 버전·조문
    for p in sorted(DIR.glob("*.xml")):
        law, arts, _adds = parse_law(p)
        con.execute("INSERT INTO law_versions VALUES (?,?,?,?,?,?,?)", (law["law_id"], law["mst"], law["version_efyd"], law["law_name"],
                    law["law_kind"], law["promul_date"], law["promul_no"]))
        con.executemany("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?)", [(law["mst"], law["version_efyd"], a["article_key"], a["article_no"],
                        a["title"], a["path"], a["efyd"], a["body"]) for a in arts])
    versions = collections.defaultdict(list)            # 법령명 키 → [(시행일, mst)] 오름차순
    for name, efyd, mst in con.execute("SELECT law_name, efyd, mst FROM law_versions ORDER BY efyd"):
        versions[key(name)].append((efyd, mst))
    arts = {(mst, efyd, no): k for mst, efyd, no, k in con.execute("SELECT mst, efyd, article_no, article_key FROM articles")}
    scope = {key(n): n for n in LAWS}                    # 띄어쓰기만 다른 이름(주택임대차보호법시행령) → 정식 이름
    today = dt.date.today().strftime("%Y%m%d")

    # 2) 판례
    rows = []
    for p in sorted((DIR / "prec").glob("*.xml")):
        x = ET.parse(p).getroot()
        rows.append((p.stem, x.findtext("사건번호"), x.findtext("법원명"), x.findtext("선고일자"), x.findtext("사건종류명"), x.findtext("판결유형"),
                     clean(x.findtext("판시사항")), clean(x.findtext("판결요지")), clean(x.findtext("참조조문")), clean(x.findtext("참조판례")),
                     clean(x.findtext("판례내용"))))
    con.executemany("INSERT INTO cases VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)

    field_refs = {r[0]: parse_ref_field(r[8]) for r in rows if r[8]}
    known = collections.Counter(ref[0] for refs in field_refs.values() for ref in refs if "부칙" not in ref[0])
    known = {n for n, c in known.items() if c >= 2} | set(LAWS)   # 본문에서 찾을 법령명 = 참조조문에 2번 이상 나온 이름 + 우리 범위
    by_no = {r[1]: r[0] for r in rows}
    for r in rows:
        cid, decided = r[0], r[3] or today
        refs, source = (field_refs[cid], "참조조문") if cid in field_refs else (parse_ref_body(r[10], known), "본문")
        for seq, (law, old, note, no, sub, para, ho, mok, raw) in enumerate(refs, 1):
            label = article_label(no, sub)
            match, mst, efyd, akey = "범위밖", None, None, None
            if "부칙" in law:
                match = "부칙"
            elif key(law) in scope:
                law = scope[key(law)]
                vs = versions[key(law)]
                at = [v for v in vs if v[0] <= decided]
                cur = [v for v in vs if v[0] <= today] or vs
                if at and at[-1] == cur[-1] and (at[-1][1], at[-1][0], label) in arts and not old:
                    match, (efyd, mst) = "정확", at[-1]
                elif cur and (cur[-1][1], cur[-1][0], label) in arts:   # 범위 이름이지만 버전 미수집(시행규칙 없는 법 등)이면 조문없음
                    match, (efyd, mst) = "현행대체", cur[-1]
                else:
                    match = "조문없음"
                akey = arts.get((mst, efyd, label)) if mst else None
            con.execute("INSERT INTO case_law_refs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (cid, seq, source, law, label, para, ho, mok, old, note, raw, match, mst, efyd, akey))
        for src, text in (("참조판례", r[9]), ("본문", r[10])):
            for court, date, no, raw in case_refs(text):
                if no != r[1]:
                    con.execute("INSERT INTO case_case_refs VALUES (?,?,?,?,?,?,?)", (cid, src, court, date, no, by_no.get(no), raw))

    # 3) 해석례
    for p in sorted((DIR / "expc").glob("*.xml")):
        x = ET.parse(p).getroot()
        con.execute("INSERT INTO interps VALUES (?,?,?,?,?,?,?,?,?)", (p.stem, x.findtext("안건명"), x.findtext("안건번호"), x.findtext("해석일자"),
                    x.findtext("해석기관명"), x.findtext("질의기관명"), clean(x.findtext("질의요지")), clean(x.findtext("회답")), clean(x.findtext("이유"))))
    con.commit()
    report(con)


def report(con):
    q = lambda s: con.execute(s).fetchall()
    print(f"→ {DB}")
    print("법령 버전", q("SELECT count(*) FROM law_versions")[0][0], "/ 조문", q("SELECT count(*) FROM articles")[0][0],
          "/ 판례", q("SELECT count(*) FROM cases")[0][0], "/ 해석례", q("SELECT count(*) FROM interps")[0][0])
    print("조문 인용", q("SELECT source, count(*), count(DISTINCT case_id) FROM case_law_refs GROUP BY source"))
    print("인용 없는 판례", q("SELECT count(*) FROM cases WHERE case_id NOT IN (SELECT case_id FROM case_law_refs)")[0][0])
    print("매칭", q("SELECT match, count(*) FROM case_law_refs GROUP BY match ORDER BY 2 DESC"))
    print("구법 표시", q("SELECT count(*) FROM case_law_refs WHERE is_old=1")[0][0])
    print("범위밖 상위", q("SELECT law_name, count(*) FROM case_law_refs WHERE match='범위밖' GROUP BY law_name ORDER BY 2 DESC LIMIT 12"))
    print("조문없음 예", q("SELECT law_name, article_no, raw FROM case_law_refs WHERE match='조문없음' LIMIT 5"))
    print("판례 인용", q("SELECT source, count(*), sum(target_case_id IS NOT NULL) FROM case_case_refs GROUP BY source"))
    print("--- 무작위 표본 (손검사용)")
    random.seed(7)
    for row in random.sample(q("SELECT source, law_name, article_no, para, is_old, match, raw FROM case_law_refs"), 15):
        print(" ", row[:6], "|", row[6][:70])


if __name__ == "__main__":
    main()
