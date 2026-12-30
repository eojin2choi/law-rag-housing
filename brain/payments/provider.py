"""PG 를 바꿀 수 있게 가운데 둔 인터페이스. 지금 구현은 toss.py(토스페이먼츠) 와 시험용 FakeProvider."""
import uuid
from dataclasses import dataclass


@dataclass
class Charge:
    ok: bool
    payment_key: str = ""
    approved_at: str = ""
    fail_reason: str = ""


class PaymentProvider:
    def issue_billing_key(self, auth_key: str, customer_key: str) -> str: ...
    def charge(self, billing_key: str, customer_key: str, amount: int, order_id: str, order_name: str) -> Charge: ...
    def cancel(self, payment_key: str, reason: str) -> bool: ...
    def payment_status(self, payment_key: str) -> str: ...


class FakeProvider(PaymentProvider):
    """테스트용. fail_next=True 면 다음 결제 한 번을 실패시킨다."""
    def __init__(self):
        self.fail_next = False
        self.charges = []

    def issue_billing_key(self, auth_key, customer_key):
        return f"bk_{customer_key}_{auth_key}"

    def charge(self, billing_key, customer_key, amount, order_id, order_name):
        if self.fail_next:
            self.fail_next = False
            return Charge(False, fail_reason="카드 한도 초과(시험)")
        self.charges.append((order_id, amount))
        return Charge(True, payment_key=f"pk_{uuid.uuid4().hex[:8]}", approved_at="2026-10-30T00:00:00+09:00")

    def cancel(self, payment_key, reason):
        return True

    def payment_status(self, payment_key):
        return "DONE"
