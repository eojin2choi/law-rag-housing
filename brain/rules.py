"""재정제(질문 정리)를 규칙으로 (2026-11-13 사용자 지시 "판단은 파이썬이"). refine_v6 프롬프트에 적힌 규칙을 그대로 코드로 옮겼다.
정하는 것: 범위(in/out/guide), 되물을지(주택/상가, 중개보수 대상), 주택/상가, 가정, 법률 용어로 바꾼 질문, 검색어.
정하지 못하면 None → pipeline.refine 이 LLM 에 넘긴다 (부동산 낱말이 하나도 없는 질문, 앞 대화에 기대는 짧은 후속 질문)."""
import re
import sqlite3

from . import config

_NAMES = None


def law_names():
    """색인한 법 이름, 긴 것부터 (질문에 법 이름이 적혀 있으면 검색어로 그대로 쓴다)."""
    global _NAMES
    if _NAMES is None:
        try:
            con = sqlite3.connect(config.DB)
            _NAMES = sorted({r[0] for r in con.execute("SELECT DISTINCT law_name FROM law_versions")}, key=len, reverse=True)
            con.close()
        except sqlite3.Error:
            _NAMES = []
    return _NAMES


# --- 범위 ---
GUIDE = re.compile(r"(니|너|네|너의|이 서비스|당신)\s*(기능|뭘|무엇|사용법|할 수 있)|기능\s*(을|좀)?\s*(안내|알려|소개)|(뭘|무엇을|뭐) 물어볼|사용법|어떻게 (써|사용)")
# 부동산과 상관없는 분야 (프롬프트 1장). 세금 낱말이 같이 있으면 부동산 세금으로 본다 ("상속받은 집 양도세")
OUT = re.compile(r"음주운전|교통사고|부당해고|해고|임금|퇴직금|폭행|사기죄|형사|이혼|양육|상속(?!세)|유치원|감염병|재활용|학교폭력|보험금")
TAX = re.compile(r"세금|양도세|양도소득|취득세|재산세|종부세|종합부동산세|비과세|과세")

# --- 주택 / 상가 단서 (프롬프트 2장 1) ---
HOUSE = re.compile(r"주택|전세|아파트|빌라|원룸|투룸|오피스텔에 (살|거주)|다가구|다세대|단독주택|옥탑|반지하|사는 집|살고 있는|살던|거주|이사|전입|실거주|"
                   r"(^|\s)집(이|을|은|에|도|주인|\s|$)|세대|행복주택|공공임대")
SHOP = re.compile(r"상가|가게|매장|점포|사무실|권리금|영업|식당|음식점|카페|학원|공장|창고")
# 주택/상가에 따라 법이 갈리는 임대차 질문
LEASE = re.compile(r"보증금|월세|임대|임차|세입자|갱신|해지|차임|관리비|원상(회복|복구)|수선|수리|계약\s*기간|계약이 끝|나가라|퇴거|"
                   r"임차권등기|확정일자|대항력|소액임차|재계약|계약\s*분쟁|밀렸|연체")
CONCEPT = re.compile(r"(이|)란\s*(무엇|뭐|\?|$)|뜻|의미|개념|정의")
FEE = re.compile(r"중개\s*수수료|부동산\s*수수료|복비|중개\s*보수|(^|\s)수수료")
OFFICETEL = re.compile(r"오피스텔")

ASK_HOUSING = {"status": "NEED_INFO", "scope": "in", "missing": "주택·상가에 따라 적용 법이 다르다", "ask": "어떤 건물의 임대차인가요?",
               "options": ["주택(아파트·빌라·원룸)입니다", "상가(가게·사무실)입니다"]}
ASK_FEE = {"status": "NEED_INFO", "scope": "in", "missing": "주택과 주택 외(상가·사무실·오피스텔)는 중개보수 요율 기준이 다르다",
           "ask": "어떤 건물의 중개보수인가요?", "options": ["주택(아파트·빌라·원룸)입니다", "상가·사무실입니다", "오피스텔입니다"]}

# --- 검색어 (프롬프트 4장) ---
# 일상어 → 법률 용어. 질문 글에서 바꾸고 검색어에도 넣는다
TERMS = [("집주인", "임대인"), ("건물주", "임대인"), ("세입자", "임차인"), ("월세", "차임"), ("전세금", "임대차보증금"), ("전세보증금", "임대차보증금"),
         ("재계약", "계약갱신"), ("전입신고", "주민등록"), ("복비", "중개보수"), ("부동산 수수료", "중개보수"), ("중개수수료", "중개보수"),
         ("원상복구", "원상회복"), ("1가구", "1세대")]
# 낱말 → 덧붙일 검색어 (법 이름·조문 용어)
TOPICS = [
    (r"중개|수수료|복비", ["공인중개사법", "공인중개사법 시행규칙", "중개보수"]),
    (r"설명.*안|확인.?설명", ["확인·설명의무", "손해배상책임"]),
    (r"양도세|양도소득|1가구|1세대|비과세|다주택", ["소득세법", "1세대 1주택", "양도소득세"]),
    (r"취득세|재산세", ["지방세법"]), (r"종부세|종합부동산세", ["종합부동산세법"]),
    (r"관리비|장기수선|입주자대표|관리사무소", ["공동주택관리법", "관리비"]),
    (r"경매|배당|입찰|낙찰|매각", ["민사집행법", "경매", "배당요구"]),
    (r"전입|주민등록", ["주민등록법", "전입신고"]),
    (r"전세\s*사기|전세사기", ["전세사기피해자 지원 및 주거안정에 관한 특별법", "전세사기피해자", "전세사기피해자 결정", "임대차보증금 반환"]),
    (r"등록\s*임대|임대사업자|임대보증금 보증|보증보험", ["민간임대주택에 관한 특별법", "임대보증금 보증"]),
    (r"공공임대|행복주택|국민임대|통합공공", ["공공주택 특별법", "입주자격"]),
    (r"청약|입주자 모집|무주택", ["주택 공급에 관한 규칙"]),
    (r"재건축|재개발|정비구역|이주비", ["도시 및 주거환경정비법"]),
    (r"빈집", ["빈집 및 소규모주택 정비에 관한 특례법", "빈집"]),
    (r"명의신탁|남의 이름", ["부동산 실권리자명의 등기에 관한 법률", "명의신탁약정"]),
    (r"전월세 신고|임대차\s*신고|계약하면 신고|거래\s*신고|토지거래허가", ["부동산 거래신고 등에 관한 법률", "주택 임대차 계약의 신고"]),
    (r"등기", ["부동산등기법"]), (r"집합건물|구분소유", ["집합건물의 소유 및 관리에 관한 법률"]),
    (r"건축|용도변경|증축|대수선|불법 건축", ["건축법"]), (r"공시가격|공시지가", ["부동산 가격공시에 관한 법률"]),
    (r"팔려|팔렸|집주인이 바뀌|주인이 바뀌|매수인|양수인", ["임차주택의 양수인", "임대인 지위 승계"]),
    (r"확정일자|우선\s*변제|먼저 받", ["확정일자", "우선변제권"]),
    (r"대항력|전입.*근저당|근저당", ["대항력"]),
    (r"갱신|재계약|연장", ["계약갱신요구권"]), (r"나가라|실거주|들어와 산", ["갱신거절"]),
    (r"올리|인상|증액", ["차임·보증금 증액청구"]), (r"밀리|밀렸|연체", ["차임 연체", "계약 해지"]),
    (r"중간에 나가|중도|해지", ["계약 해지"]), (r"묵시", ["묵시적 갱신"]),
    (r"수리|수선|비가 새|누수", ["수선의무"]), (r"원상", ["원상회복의무"]),
    (r"관리비.*(빼|공제)|공제", ["보증금 공제"]),
    (r"보증금.*(못|안).*(받|돌려)|돌려받", ["보증금 반환"]), (r"임차권\s*등기", ["임차권등기명령"]),
    (r"소액", ["소액임차인", "최우선변제"]), (r"권리금", ["권리금 회수기회 보호"]),
    (r"전대|일부를 빌려", ["전대", "임대인의 동의"]),
    (r"요건|자격|인정받", ["요건"]),
    (r"적용되|적용돼|보호받|해당되|해당하", ["적용범위"]), (r"판례", ["판례"]),
    (r"개정|시행\s*예정|곧 (시행|바뀌)|바뀌는|달라지", ["시행예정", "개정"]),
]
LEASE_LAW = {"주택": "주택임대차보호법", "상가": "상가건물 임대차보호법"}


def housing_of(text):
    """단서가 먼저 나온 쪽 ("상가 임차인도 주택임대차보호법…" → 상가)."""
    h, s = HOUSE.search(text), SHOP.search(text)
    if h and s:
        return "주택" if h.start() < s.start() else "상가"
    return "주택" if h else "상가" if s else "모름"


def known_domain(text):
    return bool(LEASE.search(text) or FEE.search(text) or HOUSE.search(text) or SHOP.search(text) or TAX.search(text)
                or any(re.search(p, text) for p, _ in TOPICS) or "부동산" in text or "토지" in text or "건물" in text)


def search_terms(text, housing, names=()):
    """질문 글 → (법률 용어로 바꾼 질문, 검색어). 검색어는 법 이름 → 조문 용어 순서, 8개까지."""
    q = text
    for a, b in TERMS:
        q = q.replace(a, b)
    kws = [n for n in names if n in text]                         # 질문에 적힌 법 이름은 그대로
    if LEASE.search(text) and housing in LEASE_LAW:
        kws.append(LEASE_LAW[housing])
    for pat, words in TOPICS:
        if re.search(pat, text):
            kws += words
    kws += [b for a, b in TERMS if a in text]
    return q, list(dict.fromkeys(kws))[:8]


def refine(first, replies=(), context="", limit=False, names=None):
    """first: 처음 질문, replies: 되물음에 대한 사용자 답들, context: 앞 대화(있으면 짧은 후속 질문은 LLM 에 넘긴다),
    limit: 되묻기 한도 도달. 돌려주는 모양은 pipeline.refine 과 같다. 정하지 못하면 None."""
    text = " ".join([first, *replies]).strip()
    if GUIDE.search(first) and not known_domain(first):
        return {"status": "COMPLETE", "scope": "guide", "question": first, "keywords": [], "housing": "모름", "assumptions": [], "by": "rules"}
    if OUT.search(text) and not TAX.search(text):
        return {"status": "COMPLETE", "scope": "out", "question": first, "keywords": [], "housing": "모름", "assumptions": [], "by": "rules"}
    if context and len(first) < 20 and not replies:                    # "판례는 없어?" — 앞 대화 주제를 이어 써야 한다
        return None
    if not known_domain(text):
        return None
    housing = housing_of(text)
    assumptions = []
    if housing == "모름":
        fee = FEE.search(text)
        lease = LEASE.search(text) and not CONCEPT.search(first)
        if fee and OFFICETEL.search(text):
            housing = "모름"
        elif (fee or lease) and not limit:
            return dict(ASK_FEE if fee else ASK_HOUSING, by="rules")
        elif lease:
            housing = "주택"
            assumptions.append("주택 임대차라고 가정")
    q, kws = search_terms(text, housing, law_names() if names is None else names)
    return {"status": "COMPLETE", "scope": "in", "question": q, "keywords": kws, "housing": housing, "assumptions": assumptions, "by": "rules"}
