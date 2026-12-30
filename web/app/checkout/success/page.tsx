"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { PAYMENTS_ENABLED } from "@/lib/site";

// 카드 등록 성공 후 돌아오는 곳 → brain 에 authKey 를 넘겨 빌링키 발급 + 첫 결제. 결제가 꺼져 있으면 아무것도 보내지 않는다.
function Confirm() {
  const sp = useSearchParams();
  const [msg, setMsg] = useState(PAYMENTS_ENABLED ? "결제를 확인하는 중입니다…" : "서비스 준비 중입니다");
  useEffect(() => {
    if (!PAYMENTS_ENABLED) return;
    fetch("/api/billing/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ plan: sp.get("plan"), cycle: sp.get("cycle"), authKey: sp.get("authKey") }),
    })
      .then(async (r) => setMsg(r.ok ? "구독이 시작되었습니다." : `결제 실패: ${(await r.json()).detail ?? r.status}`))
      .catch(() => setMsg("결제 확인 중 오류가 났습니다."));
  }, [sp]);
  return <h1 className="text-[22px] font-bold">{msg}</h1>;
}

export default function Success() {
  return (
    <main className="grid min-h-screen place-items-center px-4 text-center">
      <div>
        <Suspense><Confirm /></Suspense>
        <Link href="/search" className="mt-6 inline-block text-brand">질문하러 가기 →</Link>
      </div>
    </main>
  );
}
