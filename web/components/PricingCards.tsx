"use client";
import Link from "next/link";
import { useState } from "react";
import type { Plans } from "@/lib/plans";

// 라이너 요금제 구조: 월간/연간 알약 토글 + 플랜 카드(강조 카드 색 테두리, 정가 취소선 + 할인가)
export default function PricingCards({ data }: { data: Plans }) {
  const [cycle, setCycle] = useState<"month" | "year">("year");
  return (
    <>
      <div className="mx-auto mt-10 flex w-fit rounded-full bg-bg-soft p-1 text-[14px]">
        {(["month", "year"] as const).map((c) => (
          <button key={c} onClick={() => setCycle(c)} className={`rounded-full px-6 py-2.5 ${cycle === c ? "bg-white font-semibold shadow-sm" : "text-ink-3"}`}>
            {c === "month" ? "월간" : "연간"}
            {c === "year" && <span className="ml-1.5 text-[12px] font-semibold text-future">{data.yearly_discount_pct}% 할인</span>}
          </button>
        ))}
      </div>

      <div className="mx-auto mt-10 grid max-w-[1080px] gap-5 md:grid-cols-3">
        {data.plans.map((p) => {
          const paid = p.price && p.price.month > 0;
          const perMonth = p.price ? (cycle === "year" ? Math.round(p.price.year / 12 / 100) * 100 : p.price.month) : 0;
          const href = !p.price ? "/checkout?plan=" + p.id : paid ? `/checkout?plan=${p.id}&cycle=${cycle}` : "/search";
          return (
            <div key={p.id} className={`flex flex-col rounded-2xl border bg-white p-7 ${p.highlight ? "border-brand shadow-[0_8px_30px_rgba(35,74,122,0.12)]" : "border-line"}`}>
              <div className="flex items-center gap-2">
                <div className="text-[22px] font-semibold">{p.name}</div>
                {p.highlight && <span className="rounded bg-brand-soft px-1.5 py-0.5 text-[12px] font-semibold text-brand">추천</span>}
              </div>
              <div className="mt-1 text-[14px] text-ink-3">{p.tagline}</div>
              <div className="mt-6 h-[72px]">
                {!p.price ? (
                  <div className="text-[30px] font-semibold">문의</div>
                ) : (
                  <>
                    {paid && cycle === "year" && <div className="text-[13px] text-ink-3 line-through">₩{p.price.month.toLocaleString()}</div>}
                    <div className="text-[32px] font-semibold">₩{perMonth.toLocaleString()}</div>
                    <div className="text-[13px] text-ink-3">{paid ? (cycle === "year" ? `/월, 연간 결제 (₩${p.price.year.toLocaleString()})` : "/월") : " "}</div>
                  </>
                )}
              </div>
              <Link
                href={href}
                className={`mt-6 rounded-[10px] py-3 text-center text-[15px] font-semibold ${p.highlight ? "bg-brand text-brand-ink" : "border border-line hover:border-ink-3"}`}
              >
                {p.cta}
              </Link>
              <div className="mt-6 border-b border-line pb-4 text-[15px] font-semibold">{p.quota}</div>
              <ul className="mt-4 space-y-2.5 text-[14px] text-ink-2">
                {p.features.map((f) => (
                  <li key={f} className="flex gap-2"><span className="text-brand">✓</span>{f}</li>
                ))}
              </ul>
            </div>
          );
        })}
      </div>
      <p className="mt-6 text-center text-[13px] text-ink-3">표시 가격은 {data.vat_included ? "부가세 포함" : "부가세 별도"}입니다. 가격과 구성은 출시 전 바뀔 수 있습니다.</p>
    </>
  );
}
