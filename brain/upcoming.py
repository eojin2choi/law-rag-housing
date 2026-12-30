"""시행예정 부동산 조문을 정적 HTML 한 쪽으로 — LLM 없음, 원문 글자 그대로. 실행: python -X utf8 -m brain.upcoming [YYYY] → 설계/바뀌는조문_YYYY.html"""
import html
import sys
from collections import defaultdict

from . import config
from .search import Index, civil_lease
from .sources import changed, law_card, norm, ymd

# 세법은 이자·배당 같은 부동산 밖 조문이 섞인다 → 바뀐 줄이나 조문 제목에 이 말이 있는 것만 싣고, 뺀 조문은 이름을 적는다
TAX = ("소득세법", "지방세법")
WORDS = ("주택", "부동산", "토지", "건물", "임대", "취득세", "양도")


def rows(idx, year):
    """[(시행일, 법령, 조문 번호, 제목, 없어진 줄, 새 줄)], 뺀 조문 이름들"""
    out, skipped = [], []
    for law_id, fvs in idx.future.items():
        cur = idx.current[law_id]
        name, seen = cur["law_name"], set()
        for f in [cur] + fvs:
            for a in idx.con.execute("SELECT * FROM articles WHERE mst=? AND efyd=?", (f["mst"], f["efyd"])):
                if a["article_key"] in seen or (name == "민법" and not civil_lease(a["article_no"])):
                    continue
                seen.add(a["article_key"])
                c = law_card(idx, f"{law_id}|{a['article_key']}")
                if c:
                    vs = [(v["efyd"], v["body"]) for v in c["versions"]]
                else:                                    # 현행에 없는 새 조문 (제32조의5 등) — 카드가 없으니 판을 직접 모은다
                    vs = [("", "")]
                    for g in fvs:
                        b = idx.con.execute("SELECT body, art_efyd FROM articles WHERE mst=? AND efyd=? AND article_key=?",
                                            (g["mst"], g["efyd"], a["article_key"])).fetchone()
                        if b and norm(b["body"]) != norm(vs[-1][1]):
                            vs.append((ymd(b["art_efyd"] or g["efyd"]), b["body"]))
                for (_, old), (day, new) in zip(vs, vs[1:]):
                    if not day.startswith(year):
                        continue
                    gone, add = changed(old, new)
                    if name.startswith(TAX) and not any(w in (a["title"] or "") + "".join(gone + add) for w in WORDS):
                        skipped.append(f"{name} {a['article_no']}({day})")
                    else:
                        out.append((day, name, a["article_no"], a["title"] or "", gone, add))
    return sorted(out, key=lambda r: r[0]), skipped


def page(year, data, skipped, asof):
    e = html.escape
    days = defaultdict(list)
    for r in data:
        days[r[0]].append(r)
    toc = "".join(f'<li><a href="#d{d}">{d}</a> 조문 {len(v)}개</li>' for d, v in days.items())
    body = ""
    for d, v in days.items():
        body += f'<h2 id="d{d}">{d} 시행</h2>'
        for _, name, no, title, gone, add in v:
            body += f"<article><h3>{e(name)} {e(no)}{f'({e(title)})' if title else ''}</h3>"
            if gone:
                body += "<h4>바뀌기 전</h4><pre>" + e("\n".join(gone)) + "</pre>"
            body += ("<h4>바뀐 뒤</h4><pre class='new'>" + e("\n".join(add)) + "</pre>" if add else "<p>줄이 없어지기만 했습니다.</p>") + "</article>"
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{year}년에 바뀌는 부동산 조문</title><style>
body{{font:16px/1.65 "Malgun Gothic",sans-serif;max-width:860px;margin:0 auto;padding:24px 16px;color:#1c1c1c;background:#fff}}
h2{{border-bottom:2px solid #1c1c1c;margin-top:48px}}article{{border-bottom:1px solid #ccc;padding:8px 0 16px}}h4{{margin:12px 0 4px;font-size:14px;color:#555}}
pre{{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;font-size:15px;margin:0;padding:10px 12px;background:#f3f3f3}}pre.new{{background:#e9f3ec}}
.note{{font-size:14px;color:#555}}</style></head><body>
<h1>{year}년에 바뀌는 부동산 조문</h1>
<p>국가법령정보센터 원문에서 달라진 줄만 그대로 옮겼습니다. 조문 {len(data)}건. 요약이나 해석은 넣지 않았습니다.</p>
<p class="note">수집한 법령 가운데 가장 늦은 공포일은 {asof}입니다. 그 뒤에 공포된 개정은 들어 있지 않습니다. 법령 정보 제공이며 법률 자문이 아닙니다. 확인은 <a href="https://www.law.go.kr">국가법령정보센터</a>에서 하세요.</p>
<ul>{toc}</ul>{body}
<p class="note">세법에서 부동산과 관련된 말이 없어 뺀 조문 {len(skipped)}건: {e(', '.join(skipped)) or '없음'}</p></body></html>"""


if __name__ == "__main__":
    year = sys.argv[1] if len(sys.argv) > 1 else "2027"
    idx = Index()
    data, skipped = rows(idx, year)
    asof = ymd(idx.con.execute("SELECT max(promul_date) FROM law_versions").fetchone()[0])
    out = config.ROOT / "설계" / f"바뀌는조문_{year}.html"
    out.write_text(page(year, data, skipped, asof), encoding="utf-8")
    print(f"{out} 조문 {len(data)}건, 뺀 조문 {len(skipped)}건, 최신 공포일 {asof}")
