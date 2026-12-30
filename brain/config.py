"""설정. 키는 C:\\pythoncode\\.env 에서 읽기만 한다 (프로젝트 안에 복사하지 않음)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "부동산.db"
PLANS = ROOT / "shared" / "plans.json"


def _load_env():
    env = ROOT.parent / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))   # .env 가 '…' 로 감싼 값도 있다 (10-30: 이것 때문에 401 로 잘못 판단)


_load_env()

OPENAI_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_URL = os.environ.get("OPENAI_URL", "https://api.openai.com/v1")
# 참고사업처럼 재정제는 싼 모델, 근거를 모아 던지는 답변은 비싼 모델. 지금은 둘 다 가장 싼 것 (사용자 2026-10-30)
REFINE_MODEL = os.environ.get("REFINE_MODEL", "gpt-6-luna")
ANSWER_MODEL = os.environ.get("ANSWER_MODEL", "gpt-6-luna")
LLM_ON = os.environ.get("LLM_ENABLED", "1") == "1" and bool(OPENAI_KEY)
# 추론 강도. 10-30 실측(gpt-6-luna, 답변 1건): 기본 32.7초(추론 토큰 2,207) · low 12.9~16.9초 · none 12.9~13.7초(검사 문제 더 많음)
REFINE_EFFORT = os.environ.get("REFINE_EFFORT", "low")   # none 은 주택/상가 단서("가게")를 놓치고 되물었다 (10-30 평가 n03)
ANSWER_EFFORT = os.environ.get("ANSWER_EFFORT", "low")
# 단가 (USD / 1M 토큰, 입력·출력). gpt-6-luna $0.10/$0.50 은 11-02 제3자 집계 사이트 기준 — OpenAI 가격표로 확인 필요
PRICE_IN = float(os.environ.get("PRICE_IN", "0.10"))
PRICE_OUT = float(os.environ.get("PRICE_OUT", "0.50"))

TOP_CASES = int(os.environ.get("TOP_CASES", "6"))
TOP_ARTICLES = int(os.environ.get("TOP_ARTICLES", "6"))
MAX_REFINE_TURNS = 3
# 질문 정리: rules = 규칙이 먼저, 못 정하면 LLM (11-13 저장 결과 125문항 비교: 범위 121/121·되묻기 113/121·검색 적중 39/41 로 LLM 과 같음) · llm = 늘 LLM
REFINE_MODE = os.environ.get("REFINE_MODE", "rules")

PAYMENTS_ENABLED = os.environ.get("PAYMENTS_ENABLED", "0") == "1"   # 꺼져 있으면 /api/billing/* 라우터를 붙이지 않는다
TOSS_SECRET_KEY = os.environ.get("TOSS_SECRET_KEY", "")
