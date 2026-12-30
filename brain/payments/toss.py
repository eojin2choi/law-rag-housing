"""토스페이먼츠 정기결제(빌링) 구현. 시크릿 키는 서버 환경변수 TOSS_SECRET_KEY 에만 둔다.
⚠️ 엔드포인트·필드는 2026-10-30 기준 기억으로 쓴 것 — 켜기 전에 공식 문서(docs.tosspayments.com)로 다시 확인하고 테스트 키로 왕복 시험한다."""
import base64

import httpx

from .provider import Charge, PaymentProvider

API = "https://api.tosspayments.com/v1"


class TossProvider(PaymentProvider):
    def __init__(self, secret_key: str):
        if not secret_key:
            raise ValueError("TOSS_SECRET_KEY 없음")
        token = base64.b64encode(f"{secret_key}:".encode()).decode()
        self.h = {"Authorization": f"Basic {token}", "Content-Type": "application/json"}

    def _post(self, path, body):
        return httpx.post(f"{API}{path}", json=body, headers=self.h, timeout=30)

    def issue_billing_key(self, auth_key, customer_key):
        r = self._post("/billing/authorizations/issue", {"authKey": auth_key, "customerKey": customer_key})
        r.raise_for_status()
        return r.json()["billingKey"]

    def charge(self, billing_key, customer_key, amount, order_id, order_name):
        r = self._post(f"/billing/{billing_key}", {"customerKey": customer_key, "amount": amount,
                                                   "orderId": order_id, "orderName": order_name})
        j = r.json()
        if r.status_code == 200 and j.get("status") == "DONE":
            return Charge(True, payment_key=j["paymentKey"], approved_at=j.get("approvedAt", ""))
        return Charge(False, fail_reason=j.get("message", str(r.status_code)))

    def cancel(self, payment_key, reason):
        return self._post(f"/payments/{payment_key}/cancel", {"cancelReason": reason}).status_code == 200

    def payment_status(self, payment_key):
        r = httpx.get(f"{API}/payments/{payment_key}", headers=self.h, timeout=30)
        r.raise_for_status()
        return r.json()["status"]
