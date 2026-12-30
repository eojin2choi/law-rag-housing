"""구독 규칙. 금액은 항상 서버가 plans.json 에서 계산한다 (브라우저가 보낸 금액은 믿지 않는다).
저장소는 지금 SQLite(data/billing.db), 서비스에서는 PG 로 옮긴다 (랜딩결제설계 4-4)."""
import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timedelta

from .. import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS subscriptions (id TEXT PRIMARY KEY, user_id TEXT UNIQUE, plan TEXT, cycle TEXT, status TEXT,
    billing_key TEXT, customer_key TEXT, current_period_end TEXT, cancel_at_period_end INTEGER DEFAULT 0, fails INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS payments (id TEXT PRIMARY KEY, subscription_id TEXT, order_id TEXT UNIQUE, amount INTEGER, status TEXT,
    provider_payment_key TEXT, approved_at TEXT, fail_reason TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS webhook_events (event_id TEXT PRIMARY KEY, type TEXT, payload TEXT, received_at TEXT, processed INTEGER DEFAULT 0);
"""
MAX_FAILS = 3


class BillingError(Exception):
    pass


def load_plans(path=config.PLANS):
    return {p["id"]: p for p in json.loads(path.read_text(encoding="utf-8"))["plans"]}


def price(plan_id, cycle, plans=None):
    p = (plans or load_plans()).get(plan_id)
    if not p or not p.get("price") or cycle not in ("month", "year") or p["price"][cycle] <= 0:
        raise BillingError("결제할 수 없는 플랜")
    return p["price"][cycle], f"{p['name']} {'연간' if cycle == 'year' else '월간'}"


def customer_key(user_id):
    """PG 에 사용자 id 를 그대로 보내지 않는다."""
    return "c_" + hashlib.sha256(f"billing:{user_id}".encode()).hexdigest()[:32]


def period_end(start, cycle):
    return start + (timedelta(days=365) if cycle == "year" else timedelta(days=30))


class Billing:
    def __init__(self, provider, db_path=None, plans=None, now=datetime.now):
        self.p, self.now = provider, now
        self.plans = plans or load_plans()
        self.con = sqlite3.connect(db_path or (config.ROOT / "data" / "billing.db"), check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(SCHEMA)

    def _pay(self, sub_id, billing_key, ckey, amount, name):
        order_id = f"o_{uuid.uuid4().hex}"
        r = self.p.charge(billing_key, ckey, amount, order_id, name)
        self.con.execute("INSERT INTO payments VALUES (?,?,?,?,?,?,?,?,?)", (uuid.uuid4().hex, sub_id, order_id, amount,
                         "DONE" if r.ok else "FAILED", r.payment_key, r.approved_at, r.fail_reason, self.now().isoformat()))
        return r

    def start(self, user_id, plan_id, cycle, auth_key):
        amount, name = price(plan_id, cycle, self.plans)
        old = self.con.execute("SELECT status FROM subscriptions WHERE user_id=?", (user_id,)).fetchone()
        if old and old["status"] == "active":
            raise BillingError("이미 구독 중")
        ckey = customer_key(user_id)
        bkey = self.p.issue_billing_key(auth_key, ckey)
        sid = uuid.uuid4().hex
        r = self._pay(sid, bkey, ckey, amount, name)
        if not r.ok:
            self.con.commit()
            raise BillingError(f"첫 결제 실패: {r.fail_reason}")
        self.con.execute("INSERT OR REPLACE INTO subscriptions VALUES (?,?,?,?,?,?,?,?,0,0)", (sid, user_id, plan_id, cycle, "active",
                         bkey, ckey, period_end(self.now(), cycle).isoformat()))
        self.con.commit()
        return self.get(user_id)

    def get(self, user_id):
        r = self.con.execute("SELECT id, plan, cycle, status, current_period_end, cancel_at_period_end FROM subscriptions WHERE user_id=?",
                             (user_id,)).fetchone()
        return dict(r) if r else None

    def cancel(self, user_id):
        """다음 갱신부터 멈춘다. 남은 기간은 쓴다."""
        n = self.con.execute("UPDATE subscriptions SET cancel_at_period_end=1 WHERE user_id=? AND status='active'", (user_id,)).rowcount
        self.con.commit()
        if not n:
            raise BillingError("구독 없음")
        return self.get(user_id)

    def renew_due(self):
        """하루 1회 배치. 갱신일이 지난 구독을 결제하고, 해지 예약은 끝내고, 실패는 MAX_FAILS 번까지 다음 날 다시 시도."""
        now = self.now()
        done = {"renewed": 0, "ended": 0, "failed": 0, "suspended": 0}
        for s in self.con.execute("SELECT * FROM subscriptions WHERE status IN ('active','past_due') AND current_period_end <= ?",
                                  (now.isoformat(),)).fetchall():
            if s["cancel_at_period_end"]:
                self.con.execute("UPDATE subscriptions SET status='canceled' WHERE id=?", (s["id"],))
                done["ended"] += 1
                continue
            amount, name = price(s["plan"], s["cycle"], self.plans)
            r = self._pay(s["id"], s["billing_key"], s["customer_key"], amount, name)
            if r.ok:
                self.con.execute("UPDATE subscriptions SET status='active', fails=0, current_period_end=? WHERE id=?",
                                 (period_end(datetime.fromisoformat(s["current_period_end"]), s["cycle"]).isoformat(), s["id"]))
                done["renewed"] += 1
            elif s["fails"] + 1 >= MAX_FAILS:
                self.con.execute("UPDATE subscriptions SET status='canceled', fails=fails+1 WHERE id=?", (s["id"],))
                done["suspended"] += 1
            else:
                self.con.execute("UPDATE subscriptions SET status='past_due', fails=fails+1 WHERE id=?", (s["id"],))
                done["failed"] += 1
        self.con.commit()
        return done

    def webhook(self, event_id, etype, payload):
        """같은 이벤트가 여러 번 와도 한 번만 반영. 본문을 믿지 않고 PG 에 결제 상태를 다시 물어 맞춘다."""
        try:
            self.con.execute("INSERT INTO webhook_events VALUES (?,?,?,?,0)", (event_id, etype, json.dumps(payload, ensure_ascii=False),
                             self.now().isoformat()))
        except sqlite3.IntegrityError:
            return "duplicate"
        pk = (payload.get("data") or {}).get("paymentKey")
        if pk:
            status = self.p.payment_status(pk)
            self.con.execute("UPDATE payments SET status=? WHERE provider_payment_key=?", (status, pk))
        self.con.execute("UPDATE webhook_events SET processed=1 WHERE event_id=?", (event_id,))
        self.con.commit()
        return "ok"
