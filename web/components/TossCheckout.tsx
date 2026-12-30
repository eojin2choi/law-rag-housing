"use client";
import { useState } from "react";
import type { Plan } from "@/lib/plans";

// 토스페이먼츠 정기결제 카드 등록창. PAYMENTS_ENABLED 일 때만 /checkout 이 이 컴포넌트를 그린다 — 지금은 쓰이지 않는다(미적용).
// ⚠️ SDK 주소·함수 이름은 켜기 전에 docs.tosspayments.com 으로 다시 확인한다. 클라이언트 키(test_ck_…)만 여기 온다. 시크릿 키는 brain 에만.
const SDK = "https://js.tosspayments.com/v2/standard";

declare global {
  interface Window {
    TossPayments?: (clientKey: string) => {
      payment: (o: { customerKey: string }) => {
        requestBillingAuth: (o: { method: "CARD"; successUrl: string; failUrl: string; customerEmail?: string; customerName?: string }) => Promise<void>;
      };
    };
  }
}

function loadSdk(): Promise<void> {
  if (window.TossPayments) return Promise.resolve();
  return new Promise((ok, fail) => {
    const s = document.createElement("script");
    s.src = SDK;
    s.onload = () => ok();
    s.onerror = () => fail(new Error("결제 SDK 를 불러오지 못했습니다"));
    document.head.appendChild(s);
  });
}

export default function TossCheckout({ plan, cycle }: { plan: Plan; cycle: "month" | "year" }) {
  const [err, setErr] = useState("");
  const amount = plan.price![cycle];

  async function start() {
    setErr("");
    try {
      await loadSdk();
      const me = await fetch("/api/billing/me").then((r) => (r.ok ? r.json() : Promise.reject(new Error("로그인이 필요합니다"))));
      const toss = window.TossPayments!(process.env.NEXT_PUBLIC_TOSS_CLIENT_KEY ?? "");
      const origin = window.location.origin;
      // 성공하면 /checkout/success?authKey=…&customerKey=… 로 돌아온다 → brain /api/billing/confirm 이 빌링키 발급 + 첫 결제 (금액은 서버가 계산)
      await toss.payment({ customerKey: me.customer_key }).requestBillingAuth({
        method: "CARD",
        successUrl: `${origin}/checkout/success?plan=${plan.id}&cycle=${cycle}`,
        failUrl: `${origin}/checkout?plan=${plan.id}&cycle=${cycle}&fail=1`,
      });
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <div className="rounded-2xl border border-line p-7">
      <h1 className="text-[22px] font-bold">{plan.name} {cycle === "year" ? "연간" : "월간"} 구독</h1>
      <div className="mt-4 text-[28px] font-semibold">₩{amount.toLocaleString()}</div>
      {/* 정기결제 동의 문구는 결제 버튼 바로 위 (랜딩결제설계 4-5) */}
      <p className="mt-6 rounded-xl bg-bg-soft p-4 text-[13px] leading-6 text-ink-2">
        {cycle === "year" ? "매년" : "매월"} 같은 날 ₩{amount.toLocaleString()}(부가세 포함)이 등록한 카드로 자동 결제됩니다. 설정에서 언제든 해지할 수 있고, 해지하면 다음 결제일부터 청구되지 않습니다.
      </p>
      <button onClick={start} className="mt-6 w-full rounded-[10px] bg-brand py-3.5 text-[15px] font-semibold text-brand-ink">동의하고 카드 등록</button>
      {err && <p className="mt-3 text-[13px] text-red-600">{err}</p>}
    </div>
  );
}
