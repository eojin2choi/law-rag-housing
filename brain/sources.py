"""출처 카드 — LLM 이 아니라 코드가 DB 에서 만든다. 조문 카드에는 시행 상태(현행/시행예정)·시행일·공포일·D-day 를 붙인다 (개발계획 1장 최소 조건)."""
import re
from datetime import date
from urllib.parse import quote

from .search import today


def ymd(s):
    return f"{s[:4]}.{s[4:6]}.{s[6:8]}" if s and len(s) >= 8 else (s or "")


def dday(efyd):
    d = date(int(efyd[:4]), int(efyd[4:6]), int(efyd[6:8])) - date.today()
    return d.days


def norm(s):
    """글자만 비교하려고 빈칸과 표 테두리(─│┌…)를 뺀다. 표 폭만 다시 그린 판이 "바뀐 조문"으로 잡혔다 (12-25: 소득세법 시행령 제167조의3)."""
    return re.sub(r"[\s\u2500-\u257f]+", "", s or "")


def changed(old, new):
    """두 본문에서 서로 다른 줄만 → (없어진 줄, 새 줄). 원문 글자 그대로 돌려준다."""
    a, b = {norm(x) for x in old.splitlines()}, {norm(x) for x in new.splitlines()}
    return [x for x in old.splitlines() if norm(x) not in b], [x for x in new.splitlines() if norm(x) not in a]


def case_card(idx, cid):
    c = idx.con.execute("SELECT * FROM cases WHERE case_id=?", (cid,)).fetchone()
    if not c:
        return None
    return {"kind": "case", "key": cid, "title": f"{c['court']} {c['case_no']}", "date": ymd(c["decided"]) + " 선고",
            "holdings": c["holdings"], "quote": (c["summary"] or c["holdings"] or "")[:400],
            "url": f"https://www.law.go.kr/LSW/precInfoP.do?precSeq={cid}",
            "laws": sorted(idx.case2law.get(cid, ())), "old_laws": old_laws(idx, cid)}


def old_laws(idx, cid):
    """판결이 개정 전 법령(참조조문의 "구 ○○법")을 기준으로 한 것 — 답 끝 알림에 쓴다 (11-10 사용자 요구, 개발계획 5장 d 1단계)."""
    out = {}
    for r in idx.con.execute("SELECT law_name, article_no, old_note FROM case_law_refs WHERE case_id=? AND is_old=1 ORDER BY seq", (cid,)):
        if r["law_name"] and (r["law_name"], r["article_no"]) not in out:
            out[(r["law_name"], r["article_no"])] = {"law": r["law_name"], "no": r["article_no"] or "", "note": r["old_note"] or ""}
    return list(out.values())


def law_card(idx, key):
    law_id, akey = key.split("|", 1)
    cur = idx.current.get(law_id)
    if not cur:
        return None
    a = idx.con.execute("SELECT * FROM articles WHERE mst=? AND efyd=? AND article_key=?", (cur["mst"], cur["efyd"], akey)).fetchone()
    if not a:
        return None
    t = today()
    eff = a["art_efyd"] or cur["efyd"]
    versions = [{"status": "현행" if eff <= t else "시행예정", "efyd": ymd(eff), "promulgated": ymd(cur["promul_date"]),
                 "body": a["body"], "dday": None if eff <= t else dday(eff)}]
    for fv in idx.future.get(law_id, []):
        b = idx.con.execute("SELECT body, art_efyd FROM articles WHERE mst=? AND efyd=? AND article_key=?", (fv["mst"], fv["efyd"], akey)).fetchone()
        # 뒤에 시행될 판은 앞 판의 개정을 품고 있다 → 바로 앞에 실은 판과 비교한다 (현행과만 비교하면 같은 개정이 판마다 되풀이됐다, 최대 8번)
        if b and norm(b["body"]) != norm(versions[-1]["body"]):
            e = b["art_efyd"] or fv["efyd"]
            versions.append({"status": "시행예정", "efyd": ymd(e), "promulgated": ymd(fv["promul_date"]), "body": b["body"], "dday": dday(e)})
    name = cur["law_name"]
    return {"kind": "law", "key": key, "title": f"{name} {a['article_no']}" + (f"({a['title']})" if a["title"] else ""),
            "quote": a["body"][:400], "versions": versions,
            "url": f"https://www.law.go.kr/법령/{quote(name)}/{quote(a['article_no'])}",
            "cases": len(idx.law2case.get(key, ()))}


def interp_card(idx, iid):
    i = idx.con.execute("SELECT * FROM interps WHERE interp_id=?", (iid,)).fetchone()
    if not i:
        return None
    return {"kind": "interp", "key": iid, "title": i["title"], "date": ymd(i["interp_date"]) + f" 회신 · {i['agency']}",
            "question": i["question"], "quote": (i["answer"] or "")[:400],
            "url": f"https://www.law.go.kr/LSW/expcInfoP.do?expcSeq={iid}"}


CARD = {"case": case_card, "law": law_card, "interp": interp_card}


def card(idx, kind, key):
    f = CARD.get(kind)
    return f(idx, key) if f else None
