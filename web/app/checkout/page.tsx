import Link from "next/link";
import SiteHeader from "@/components/SiteHeader";
import TossCheckout from "@/components/TossCheckout";
import { loadPlans } from "@/lib/plans";
import { PAYMENTS_ENABLED, SITE } from "@/lib/site";

export const metadata = { title: `결제 | ${SITE.name}` };

// 지금은 "서비스 준비 중입니다" 만. NEXT_PUBLIC_PAYMENTS_ENABLED=true 가 되어야 결제위젯을 그린다 (랜딩결제설계 3-2)
export default async function CheckoutPage({ searchParams }: { searchParams: Promise<{ plan?: string; cycle?: string }> }) {
  const { plan = "pro", cycle = "year" } = await searchParams;
  if (!PAYMENTS_ENABLED) {
    return (
      <>
        <SiteHeader />
        <main className="grid min-h-[calc(100vh-64px)] place-items-center bg-bg-soft px-4">
          <div className="w-full max-w-[400px] rounded-3xl bg-white p-10 text-center shadow-[0_8px_40px_rgba(20,30,50,0.08)]">
            <div className="mx-auto grid h-16 w-16 place-items-center rounded-2xl bg-brand-soft text-[28px]">🛠</div>
            <h1 className="mt-6 text-[22px] font-bold">서비스 준비 중입니다</h1>
            <Link href="/pricing" className="mt-8 block rounded-[10px] bg-brand py-3 text-[15px] font-semibold text-brand-ink">요금제로 돌아가기</Link>
          </div>
        </main>
      </>
    );
  }
  const p = loadPlans().plans.find((x) => x.id === plan);
  return (
    <>
      <SiteHeader />
      <main className="mx-auto max-w-[560px] px-4 py-16">
        {p && p.price ? <TossCheckout plan={p} cycle={cycle === "month" ? "month" : "year"} /> : <p>결제할 수 없는 플랜입니다.</p>}
      </main>
    </>
  );
}
