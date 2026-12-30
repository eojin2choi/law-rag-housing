"""갱신 배치 — 하루 1회(작업 스케줄러). PAYMENTS_ENABLED=1 이 아니면 아무것도 하지 않는다.
사용: python -m brain.payments.renew"""
from .. import config
from .service import Billing
from .toss import TossProvider

if __name__ == "__main__":
    if not config.PAYMENTS_ENABLED:
        print("결제 꺼짐 (PAYMENTS_ENABLED=0) — 건너뜀")
    else:
        print(Billing(TossProvider(config.TOSS_SECRET_KEY)).renew_due())
