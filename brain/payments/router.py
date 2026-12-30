"""/api/billing/* — main.py 가 PAYMENTS_ENABLED=1 일 때만 붙인다. 지금은 붙이지 않는다(미적용).
사용자 확인(user_id)은 로그인 방식이 정해지면 current_user 를 바꾼다 (랜딩결제설계 6장 4번)."""
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel

from .. import config
from .service import Billing, BillingError, customer_key
from .toss import TossProvider

router = APIRouter(prefix="/api/billing")
_billing = None


def billing():
    global _billing
    if _billing is None:
        _billing = Billing(TossProvider(config.TOSS_SECRET_KEY))
    return _billing


def current_user(x_user_id: str = Header(default="")):
    if not x_user_id:                           # 로그인 미정 — 임시로 헤더. 켜기 전 반드시 세션 인증으로 바꾼다
        raise HTTPException(401, "로그인 필요")
    return x_user_id


class Confirm(BaseModel):
    plan: str
    cycle: str
    authKey: str


@router.post("/confirm")
def confirm(body: Confirm, user=Depends(current_user), b: Billing = Depends(billing)):
    try:
        return b.start(user, body.plan, body.cycle, body.authKey)
    except BillingError as e:
        raise HTTPException(400, str(e))


@router.post("/cancel")
def cancel(user=Depends(current_user), b: Billing = Depends(billing)):
    try:
        return b.cancel(user)
    except BillingError as e:
        raise HTTPException(400, str(e))


@router.get("/me")
def me(user=Depends(current_user), b: Billing = Depends(billing)):
    return {**(b.get(user) or {"plan": "free"}), "customer_key": customer_key(user)}   # 카드 등록창에 넘길 PG 고객 키


@router.post("/webhook")
async def webhook(req: Request, b: Billing = Depends(billing)):
    j = await req.json()
    eid = req.headers.get("tosspayments-webhook-transmission-id") or j.get("eventId") or j.get("createdAt", "")
    return {"result": b.webhook(eid, j.get("eventType", ""), j)}
