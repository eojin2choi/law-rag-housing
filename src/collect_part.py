"""파트(분야) 수집 — 그 분야의 법령 버전 + 판례 + 법령해석례 원본 XML 을 받는다.

사용:
  python src/collect_part.py                  끝까지 받는다 (끊겨도 다시 돌리면 받은 것은 건너뛴다)
  python src/collect_part.py --until 06:00    그 시각이 되면 멈춘다 (작업 스케줄러용)
  python src/collect_part.py --limit 3        본문 3건만 받아 본다

호출 간격은 10~30초 랜덤 (2026-10-20 사용자 지시: 새벽 1~6시 이틀 안에 끝나게).
대상 목록은 처음 실행 때 한 번 받아 targets.json 에 고정한다 — 며칠에 나눠 받아도 같은 목록.

저장: data/raw/<파트>/<법령ID>_<MST>_<시행일자>.xml   (chunk.py 가 읽는 자리)
      data/raw/<파트>/prec/<판례일련번호>.xml, expc/<법령해석례일련번호>.xml
      data/raw/<파트>/list/*.xml (목록 원본), targets.json, collect.log
"""
import argparse
import ctypes
import datetime as dt
import json
import random
import time
import xml.etree.ElementTree as ET

from collect import RAW, get, read_oc

PART = "부동산"
LAWS = [  # 법령명 정확 일치. 현행 + 시행예정 버전을 다 받는다
    "주택임대차보호법", "주택임대차보호법 시행령",
    "상가건물 임대차보호법", "상가건물 임대차보호법 시행령",
    "전세사기피해자 지원 및 주거안정에 관한 특별법",
    "전세사기피해자 지원 및 주거안정에 관한 특별법 시행령",
    "전세사기피해자 지원 및 주거안정에 관한 특별법 시행규칙",
    "주택임대차계약증서상의 확정일자 부여 및 임대차 정보제공에 관한 규칙",
    "주택임대차계약증서의 확정일자 부여 및 정보제공에 관한 규칙",
    "상가건물 임대차계약서상의 확정일자 부여 및 임대차 정보제공에 관한 규칙",
    "민법",  # 임대차 조문(제618~654조)만 쓸 것. 자르는 건 정규화 단계
]
# 2026-10-30 범위 넓힘 (사용자: 휴대폰 시험에서 중개수수료·관리비·보증보험·1가구 2주택이 "모름"). 법률 + 시행령 + 시행규칙.
# 10-17 계획의 공인중개사법·거래신고법이 10-20 에 기록 없이 빠졌던 것을 되돌리고, 부동산 질문에 자주 걸리는 법을 더한다.
# 원본은 넓게 받고, 색인에 넣을지는 평가로 정한다.
_WIDE = ["공인중개사법", "부동산 거래신고 등에 관한 법률", "공동주택관리법", "민간임대주택에 관한 특별법", "민사집행법", "주민등록법",
         "주택법", "집합건물의 소유 및 관리에 관한 법률", "부동산등기법", "부동산 실권리자명의 등기에 관한 법률", "주택도시기금법",
         "공공주택 특별법", "건축법", "도시 및 주거환경정비법", "빈집 및 소규모주택 정비에 관한 특례법", "부동산 가격공시에 관한 법률",
         "종합부동산세법", "소득세법", "지방세법"]
LAWS += [f"{n}{s}" for n in _WIDE for s in ("", " 시행령", " 시행규칙")] + ["주택공급에 관한 규칙", "민사집행규칙", "부동산등기규칙"]  # 시행령·시행규칙이 없는 법(민사집행법·부동산등기법 등)은 이름만 빠진다
SEARCHES = [  # (target, 본문검색어). 가운뎃점(·)은 query 에 넣으면 응답이 깨진다
    ("prec", "주택임대차보호법"),
    ("prec", "상가건물 임대차보호법"),
    ("prec", "전세사기피해자"),
    ("expc", "주택임대차보호법"),
    ("expc", "상가건물 임대차보호법"),
]
# 2026-10-30 범위 넓힘 1순위 — 판례 건수가 적고 사용자 질문(중개수수료·관리비·보증보험·전입신고)에 바로 걸리는 법.
# 주택법·건축법·민사집행법·세금 등 큰 법(각 1,000~19,000건)은 1순위 결과를 보고 정한다. 기존 대상에는 --add-searches 로 덧붙인다
WIDE_SEARCHES = [(t, n) for n in ("공인중개사법", "공동주택관리법", "민간임대주택에 관한 특별법", "주민등록법", "주택도시기금법",
                                  "공공주택 특별법", "집합건물의 소유 및 관리에 관한 법률", "부동산 실권리자명의 등기에 관한 법률",
                                  "빈집 및 소규모주택 정비에 관한 특례법") for t in ("prec", "expc")]
ID_FIELD = {"prec": "판례일련번호", "expc": "법령해석례일련번호"}
# 국세 판례는 API 가 본문을 안 준다("일치하는 판례가 없습니다", 2026-10-21 실측 49/49). 세금 사건이라 임대차 질문과도 멀다
SKIP_SOURCE = "국세법령정보시스템"
NO_BODY = "일치하는".encode()  # 본문 없음 응답 — 차단이 아니므로 연속 실패로 세지 않는다
LIST_PAGE = 100
GAP = (10, 30)       # 호출 간격(초) 랜덤 범위
MAX_FAIL_STREAK = 5  # 연속 실패가 이만큼이면 차단으로 보고 멈춘다

DIR = RAW / PART


def log(msg):
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    with open(DIR / "collect.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


class Caller:
    """모든 API 호출을 여기로 보낸다 — 간격·마감 시각을 한곳에서 지킨다."""

    def __init__(self, oc, deadline):
        self.oc, self.deadline, self.last = oc, deadline, 0.0

    def __call__(self, endpoint, **params):
        wait = self.last + random.uniform(*GAP) - time.time()
        if wait > 0:
            time.sleep(wait)
        if self.deadline and dt.datetime.now() >= self.deadline:
            raise TimeoutError
        self.last = time.time()
        return get(endpoint, self.oc, **params)


def law_targets():
    """법령 버전 = 가장 최근 전체 목록 스냅샷(collect.py 가 받은 eflaw 목록)에서 LAWS 이름과 정확히 같은 것."""
    lists = sorted(RAW.glob("*/list_nw*_p*.xml"))
    snap = max(p.parent.name for p in lists)  # 가장 최근 목록 스냅샷
    laws = {}
    for p in (q for q in lists if q.parent.name == snap):
        for law in ET.parse(p).getroot().findall("law"):
            if law.findtext("법령명한글") in LAWS:
                key = f"{law.findtext('법령ID')}_{law.findtext('법령일련번호')}_{law.findtext('시행일자')}"
                laws[key] = {"법령명": law.findtext("법령명한글"), "MST": law.findtext("법령일련번호"),
                             "시행일자": law.findtext("시행일자")}
    log(f"법령 버전 {len(laws)}개 (목록 스냅샷 {snap})")
    return laws


def build_targets(call):
    """법령 버전은 이미 받은 전체 목록(eflaw)에서, 판례·해석례는 목록 API 로 찾아 고정한다."""
    (DIR / "list").mkdir(parents=True, exist_ok=True)
    laws = law_targets()
    docs = search_targets(call, SEARCHES, {"prec": {}, "expc": {}})
    return {"만든시각": dt.datetime.now().isoformat(timespec="seconds"), "법령": laws, **docs}


def search_targets(call, searches, docs):
    """본문검색 목록을 끝까지 넘기며 docs 에 더한다 (이미 있는 문서는 검색어만 덧붙는다)."""
    (DIR / "list").mkdir(parents=True, exist_ok=True)
    for target, query in searches:
        page = 1
        while True:
            body = call("lawSearch.do", target=target, query=query, search=2, display=LIST_PAGE, page=page)
            (DIR / "list" / f"{target}_{query}_p{page}.xml").write_bytes(body)
            root = ET.fromstring(body)
            items = [c for c in root if c.find(ID_FIELD[target]) is not None]
            for it in items:
                if it.findtext("데이터출처명") == SKIP_SOURCE:
                    continue
                doc = docs[target].setdefault(it.findtext(ID_FIELD[target]), {"검색어": []})
                doc["검색어"].append(query)
                doc["제목"] = it.findtext("사건명") or it.findtext("안건명")
            total = int(root.findtext("totalCnt") or 0)
            if not items or page * LIST_PAGE >= total:
                break
            page += 1
        log(f"{target} '{query}': totalCnt {total}")
    log(f"판례 {len(docs['prec'])}건, 해석례 {len(docs['expc'])}건 (검색어 간 중복 제거)")
    return docs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--until", help="HH:MM — 이 시각이 되면 멈춘다")
    ap.add_argument("--limit", type=int, help="본문을 이 건수만 받는다 (시험용)")
    ap.add_argument("--refresh-laws", action="store_true", help="targets.json 의 법령 목록을 LAWS·최신 목록 스냅샷으로 다시 만든다")
    ap.add_argument("--add-searches", action="store_true", help="WIDE_SEARCHES 중 아직 안 한 검색어의 판례·해석례를 대상에 덧붙인다")
    ap.add_argument("--gap", help="호출 간격 '최소,최대' 초 (기본 10,30). 10-30 범위 넓힘 수집은 3,6 (사용자 승인)")
    args = ap.parse_args()
    if args.gap:
        global GAP
        GAP = tuple(float(x) for x in args.gap.split(","))

    oc = read_oc()
    if not oc:
        raise SystemExit("LAW_OC 가 .env 에 없습니다.")
    DIR.mkdir(parents=True, exist_ok=True)
    deadline = None
    if args.until:
        h, m = map(int, args.until.split(":"))
        deadline = dt.datetime.now().replace(hour=h, minute=m, second=0, microsecond=0)
        if deadline <= dt.datetime.now():
            deadline += dt.timedelta(days=1)
    call = Caller(oc, deadline)
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # 도는 동안 절전 막기 (ES_CONTINUOUS|ES_SYSTEM_REQUIRED)
    log(f"시작 — 간격 {GAP[0]}~{GAP[1]}초, 마감 {deadline or '없음'}")

    try:
        tfile = DIR / "targets.json"
        if tfile.exists():
            targets = json.loads(tfile.read_text(encoding="utf-8"))
            if args.refresh_laws:                    # 법령 범위만 새 목록으로 (판례·해석례 목록은 그대로)
                targets["법령"] = law_targets()
                tfile.write_text(json.dumps(targets, ensure_ascii=False, indent=1), encoding="utf-8")
            done = set(targets.get("검색어", [f"{t}:{q}" for t, q in SEARCHES]))
            new = [(t, q) for t, q in WIDE_SEARCHES if f"{t}:{q}" not in done] if args.add_searches else []
            if new:                                  # 목록을 다 받은 뒤에만 저장 — 중간에 마감되면 다음 실행 때 처음부터
                docs = search_targets(call, new, {"prec": targets["prec"], "expc": targets["expc"]})
                targets.update(docs, 검색어=sorted(done | {f"{t}:{q}" for t, q in new}))
                tfile.write_text(json.dumps(targets, ensure_ascii=False, indent=1), encoding="utf-8")
        else:
            targets = build_targets(call)
            tfile.write_text(json.dumps(targets, ensure_ascii=False, indent=1), encoding="utf-8")

        todo = [("law", k, DIR / f"{k}.xml") for k in targets["법령"]]
        todo += [(t, i, DIR / t / f"{i}.xml") for t in ("prec", "expc") for i in targets[t]]
        todo = [x for x in todo if not x[2].exists() and not x[2].with_suffix(".none").exists()]
        if args.limit:
            todo = todo[:args.limit]
        log(f"남은 본문 {len(todo)}건 (평균 {sum(GAP) / 2:.0f}초 → 약 {len(todo) * sum(GAP) / 2 / 3600:.1f}시간)")

        streak = 0
        for i, (kind, key, path) in enumerate(todo, 1):
            try:
                if kind == "law":
                    v = targets["법령"][key]
                    body = call("lawService.do", target="eflaw", MST=v["MST"], efYd=v["시행일자"])
                else:
                    body = call("lawService.do", target=kind, ID=key)
                path.parent.mkdir(exist_ok=True)
                if NO_BODY in body:
                    path.with_suffix(".none").write_bytes(body)  # 다음 실행 때 다시 부르지 않게 표시
                    log(f"본문 없음 {kind} {key}")
                    continue
                root = ET.fromstring(body)
                if root.tag == "Response" or len(root) == 0:  # 인증 실패 등 오류 응답
                    raise RuntimeError(body[:200].decode("utf-8", "replace"))
                path.write_bytes(body)
                streak = 0
            except TimeoutError:
                raise
            except Exception as e:
                streak += 1
                log(f"실패 {kind} {key}: {str(e)[:200]}")
                if streak >= MAX_FAIL_STREAK:
                    log(f"연속 실패 {streak}건 — 이용 제한·IP 변경 가능성. 멈춤")
                    return
            if i % 50 == 0 or i == len(todo):
                log(f"  {i}/{len(todo)}")
        log("완료")
    except TimeoutError:
        log("마감 시각 — 멈춤. 다음 실행 때 이어 받는다")


if __name__ == "__main__":
    main()
