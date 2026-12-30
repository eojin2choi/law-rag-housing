import SiteFooter from "@/components/SiteFooter";
import SiteHeader from "@/components/SiteHeader";
import { SITE } from "@/lib/site";

// 이용약관 — 유료화 전 실제 약관으로 바꾼다 (랜딩결제설계 4-5)
export default function Terms() {
  return (
    <>
      <SiteHeader />
      <main className="mx-auto min-h-[60vh] max-w-[760px] px-4 py-20">
        <h1 className="text-[28px] font-bold">이용약관</h1>
        <p className="mt-6 text-[15px] leading-7 text-ink-2">서비스 준비 중입니다. 정식 약관은 서비스 출시 전에 게시합니다.</p>
        <p className="mt-4 text-[15px] leading-7 text-ink-2">{SITE.notice}</p>
      </main>
      <SiteFooter />
    </>
  );
}
