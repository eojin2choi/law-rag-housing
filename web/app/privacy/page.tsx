import SiteFooter from "@/components/SiteFooter";
import SiteHeader from "@/components/SiteHeader";

// 개인정보처리방침 — 로그인·결제를 켜기 전 실제 방침으로 바꾼다 (랜딩결제설계 4-5)
export default function Privacy() {
  return (
    <>
      <SiteHeader />
      <main className="mx-auto min-h-[60vh] max-w-[760px] px-4 py-20">
        <h1 className="text-[28px] font-bold">개인정보처리방침</h1>
        <p className="mt-6 text-[15px] leading-7 text-ink-2">서비스 준비 중입니다. 지금은 회원가입과 결제를 받지 않으며, 질문 내용은 서비스 개선을 위한 기록 외에 수집하지 않습니다.</p>
      </main>
      <SiteFooter />
    </>
  );
}
