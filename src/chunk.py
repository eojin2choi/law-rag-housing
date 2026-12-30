"""원본 XML → 청크(data/chunks.jsonl). 1 조문 = 1 청크, 앞에 "법령명 > 장 > 제N조(제목)" 헤더.

- 법령마다 기준일(오늘) 시점의 현행 버전은 조문 전부를 넣는다.
- 시행예정 버전은 현행과 본문이 달라지는 조문만 넣는다 (같은 조문 중복 방지).
- 부칙은 그 버전 공포번호의 부칙 하나만 넣는다 (지난 개정 부칙 수십 개는 뺀다).
- 별표는 아직 안 넣는다 (계획서 Q4).

사용: python src/chunk.py   (data/raw 아래 전부)
"""
import datetime as dt
import json
import pathlib
import re
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "chunks.jsonl"
BODY_TAGS = ("조문내용", "항내용", "호내용", "목내용")
LEVELS = ("편", "장", "절", "관")


def text_of(el):
    return re.sub(r"[ \t]+", " ", "".join(el.itertext())).strip()


def article_label(unit):
    no, sub = unit.findtext("조문번호"), unit.findtext("조문가지번호")
    return f"제{no}조" + (f"의{sub}" if sub and sub != "0" else "")


def parse(path):
    root = ET.parse(path).getroot()
    info = root.find("기본정보")
    law = {
        "law_id": info.findtext("법령ID"),
        "law_name": info.findtext("법령명_한글").strip(),
        "law_kind": info.findtext("법종구분").strip(),
        "promul_date": info.findtext("공포일자"),
        "promul_no": info.findtext("공포번호"),
        "version_efyd": path.stem.split("_")[2],
        "mst": path.stem.split("_")[1],
    }
    path_parts, articles = {}, []
    for unit in root.findall("조문/조문단위"):
        if unit.findtext("조문여부") == "전문":     # 편·장·절 제목
            head = text_of(unit.find("조문내용"))
            m = re.match(r"제\s*\d+\s*(?:의\s*\d+\s*)?(편|장|절|관)", head)
            if m:
                lv = LEVELS.index(m.group(1))
                path_parts = {k: v for k, v in path_parts.items() if LEVELS.index(k) < lv}
                path_parts[m.group(1)] = re.sub(r"\s*<.*$", "", head)
            continue
        body = "\n".join(t for el in unit.iter() if el.tag in BODY_TAGS for t in [text_of(el)] if t)
        if not body or re.search(r"^\S+\s*삭제", body) and len(body) < 40:
            continue
        articles.append({
            "article_key": unit.get("조문키"),
            "article_no": article_label(unit),
            "title": (unit.findtext("조문제목") or "").strip(),
            "path": " > ".join(path_parts[k] for k in LEVELS if k in path_parts),
            "efyd": unit.findtext("조문시행일자") or law["version_efyd"],
            "body": body,
        })
    addenda = []
    for unit in root.findall("부칙/부칙단위"):
        if unit.findtext("부칙공포번호") == law["promul_no"]:
            addenda.append({"article_key": "부칙", "article_no": "부칙", "title": f"<제{law['promul_no']}호>",
                            "path": "", "efyd": law["version_efyd"], "body": text_of(unit.find("부칙내용"))})
    return law, articles, addenda


def to_chunk(law, a, kind):
    header = " > ".join(x for x in (law["law_name"], a["path"],
                                    f"{a['article_no']}({a['title']})" if a["title"] else a["article_no"]) if x)
    return {**law, **{k: a[k] for k in ("article_key", "article_no", "title", "path", "efyd")},
            "kind": kind, "id": f"{law['mst']}_{law['version_efyd']}_{a['article_key']}",
            "header": header, "text": a["body"], "rag_text": f"{header}\n{a['body']}"}


def main():
    today = dt.date.today().strftime("%Y%m%d")
    files = {}
    for p in sorted(RAW.glob("*/*.xml")):
        if not p.name.startswith("list_"):
            files[p.name] = p          # 같은 버전이 여러 스냅샷에 있으면 최신 폴더 것
    by_law = {}
    for p in files.values():
        by_law.setdefault(p.stem.split("_")[0], []).append(p)

    chunks = []
    for law_id, paths in by_law.items():
        paths.sort(key=lambda p: p.stem.split("_")[2])
        current = [p for p in paths if p.stem.split("_")[2] <= today]
        pending = [p for p in paths if p.stem.split("_")[2] > today]
        base_text = {}
        if current:
            law, arts, adds = parse(current[-1])
            for a in arts:
                base_text[a["article_key"]] = a["body"]
                chunks.append(to_chunk(law, a, "조문"))
            chunks += [to_chunk(law, a, "부칙") for a in adds]
        for p in pending:
            law, arts, adds = parse(p)
            for a in arts:
                if base_text.get(a["article_key"]) != a["body"]:
                    chunks.append(to_chunk(law, a, "조문"))
            chunks += [to_chunk(law, a, "부칙") for a in adds]

    seen, out = set(), []
    for c in chunks:                   # 같은 MST 의 시행일자만 다른 버전이 같은 부칙을 또 낸다
        key = (c["law_id"], c["kind"], c["text"])
        if key not in seen:
            seen.add(key)
            out.append(c)
    with OUT.open("w", encoding="utf-8") as f:
        for c in out:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"법령 {len(by_law)}개, 청크 {len(out)}개 → {OUT}")


if __name__ == "__main__":
    main()
