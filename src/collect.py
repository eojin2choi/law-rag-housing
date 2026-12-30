"""전체 법령 수집 — 현행(nw=3) + 시행예정(nw=2) 목록과 본문 원본 XML 을 스냅샷으로 저장한다.

사용:
  python src/collect.py              전체 수집 (LAW_OC 필요). 끊겨도 다시 돌리면 받은 것은 건너뛴다
  python src/collect.py --limit 5    본문 5건만 받아 본다 (LAW_OC 없으면 가이드 예시 OC=test 로)
  python src/collect.py --name 산업안전보건법 --name "산업안전보건법 시행령"   법령명이 정확히 같은 것만

저장: data/raw/<YYYYMMDD>/list_nw<N>_p<P>.xml, <법령ID>_<MST>_<시행일자>.xml, manifest.json
"""
import argparse
import datetime as dt
import json
import pathlib
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENV = ROOT.parent / ".env"
RAW = ROOT / "data" / "raw"
BASE = "http://www.law.go.kr/DRF"
PAGE = 1000          # 2026-10-17 실측: display=1000 이 한 번에 온다
SLEEP = 2.0          # 호출 간격(초). 공개된 한도는 없고 "과도한 호출 시 이용 제한" 주의사항만 있다 → 천천히
MAX_FAIL_STREAK = 5  # 연속 실패가 이만큼이면 차단으로 보고 멈춘다 (계속 두드리지 않는다)
TEST_LIMIT = 10      # OC=test 로는 이만큼만 받는다


def read_oc():
    if not ENV.exists():
        return None
    for line in ENV.read_text(encoding="utf-8").splitlines():
        key, _, val = line.partition("=")
        if key.strip() == "LAW_OC" and val.strip():
            return val.strip()
    return None


def get(endpoint, oc, **params):
    url = f"{BASE}/{endpoint}?" + urllib.parse.urlencode({"OC": oc, "type": "XML", **params})
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read()
        except Exception as e:  # 네트워크 오류는 재시도
            last = e
            time.sleep(10 * 3 ** attempt)  # 10, 30, 90초
    raise RuntimeError(f"{endpoint} {params}: {last}")


def list_versions(oc, nw, snap):
    """목록을 끝까지 넘기며 받는다. 반환: [(법령ID, MST, 시행일자, 법령명, 법령구분명)]"""
    out, page = [], 1
    while True:
        body = get("lawSearch.do", oc, target="eflaw", nw=nw, display=PAGE, page=page)
        (snap / f"list_nw{nw}_p{page}.xml").write_bytes(body)
        root = ET.fromstring(body)
        if root.findtext("resultCode") not in (None, "00"):
            raise RuntimeError(f"목록 오류 nw={nw}: {root.findtext('resultMsg')}")
        laws = root.findall("law")
        for law in laws:
            out.append((law.findtext("법령ID"), law.findtext("법령일련번호"), law.findtext("시행일자"),
                        law.findtext("법령명한글"), law.findtext("법령구분명")))
        total = int(root.findtext("totalCnt") or 0)
        if not laws or page * PAGE >= total:
            return out, total
        page += 1
        time.sleep(SLEEP)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, help="본문을 이 건수만 받는다 (시험용)")
    ap.add_argument("--name", action="append", help="이 법령명(정확히 일치)만 받는다. 여러 번 줄 수 있다")
    args = ap.parse_args()

    oc = read_oc()
    if not oc:
        if (args.limit or 0) > TEST_LIMIT or not (args.limit or args.name):
            sys.exit(f"LAW_OC 가 {ENV} 에 없습니다. 시험만 하려면 --limit {TEST_LIMIT} 이하로 돌리십시오.")
        args.limit = args.limit or TEST_LIMIT
        print("LAW_OC 없음 → 가이드 예시 OC=test 로 시험 수집합니다.")
        oc = "test"

    snap = RAW / dt.date.today().strftime("%Y%m%d")
    snap.mkdir(parents=True, exist_ok=True)
    have = {p.name for p in RAW.glob("*/*.xml") if not p.name.startswith("list_")}

    versions, totals = {}, {}
    for nw, label in ((3, "현행"), (2, "시행예정")):
        rows, totals[label] = list_versions(oc, nw, snap)
        for law_id, mst, efyd, name, kind in rows:
            versions.setdefault((law_id, mst, efyd), {"법령명": name, "법령구분": kind, "목록": []})["목록"].append(label)
        print(f"{label}: 목록 {len(rows)}건 / totalCnt {totals[label]}")

    todo = [k for k in versions if f"{k[0]}_{k[1]}_{k[2]}.xml" not in have]
    already = len(versions) - len(todo)
    if args.name:
        todo = [k for k in todo if versions[k]["법령명"] in args.name]
    if args.limit:
        todo = todo[:args.limit]
    print(f"버전 {len(versions)}개 중 이미 받음 {already}, 이번에 받을 것 {len(todo)}")

    print(f"호출 간격 {SLEEP}초 → 예상 {len(todo) * SLEEP / 3600:.1f}시간 이상")
    failed, streak, stopped = [], 0, None
    for i, (law_id, mst, efyd) in enumerate(todo, 1):
        name = f"{law_id}_{mst}_{efyd}.xml"
        try:
            body = get("lawService.do", oc, target="eflaw", MST=mst, efYd=efyd)
            if ET.fromstring(body).tag != "법령":
                raise RuntimeError(body[:200].decode("utf-8", "replace"))
            (snap / name).write_bytes(body)
            streak = 0
        except Exception as e:
            failed.append({"파일": name, "법령명": versions[(law_id, mst, efyd)]["법령명"], "오류": str(e)[:300]})
            streak += 1
            if streak >= MAX_FAIL_STREAK:
                stopped = f"연속 실패 {streak}건 — 이용 제한 가능성. {i}/{len(todo)} 에서 멈춤"
                print(stopped, flush=True)
                break
        if i % 100 == 0 or i == len(todo):
            print(f"  {i}/{len(todo)} 실패 {len(failed)}", flush=True)
        time.sleep(SLEEP)

    manifest = {
        "스냅샷": snap.name,
        "실행시각": dt.datetime.now().isoformat(timespec="seconds"),
        "OC": "test" if oc == "test" else "LAW_OC",
        "목록_totalCnt": totals,
        "버전수": len(versions),
        "법령구분별": {},
        "이번_요청": len(todo),
        "실패": failed,
        "중단": stopped,
    }
    for v in versions.values():
        manifest["법령구분별"][v["법령구분"]] = manifest["법령구분별"].get(v["법령구분"], 0) + 1
    (snap / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"완료. 실패 {len(failed)}건 → {snap / 'manifest.json'}")


if __name__ == "__main__":
    main()
