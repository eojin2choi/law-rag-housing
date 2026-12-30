import Faq from "@/components/Faq";
import PricingCards from "@/components/PricingCards";
import SiteFooter from "@/components/SiteFooter";
import SiteHeader from "@/components/SiteHeader";
import { loadPlans } from "@/lib/plans";
import { SITE } from "@/lib/site";

export const metadata = { title: `요금제 | ${SITE.name}` };

const FAQ: [string, string][] = [
  ["무료로 사용할 수 있나요?", "네. Free 플랜으로 매달 정해진 횟수만큼 질문할 수 있어요."],
  ["어떤 결제 방법을 쓸 수 있나요?", "유료 결제는 서비스 준비 중입니다. 열리면 신용·체크카드 정기결제부터 지원할 예정이에요."],
  ["환불을 받을 수 있나요?", "결제 후 7일 안에 사용하지 않았다면 전액 환불해 드릴 예정이에요. 자세한 기준은 이용약관에 안내합니다."],
  ["구독은 어떻게 취소하나요?", "설정에서 언제든 해지할 수 있고, 남은 기간까지는 그대로 쓸 수 있어요."],
  ["결제했는데 플랜이 바뀌지 않으면요?", "결제가 열린 뒤 이런 일이 생기면 고객 문의로 알려 주세요. 결제 기록을 확인해 바로 반영해 드려요."],
];

export default function PricingPage() {
  const data = loadPlans();
  return (
    <>
      <SiteHeader />
      <main>
        <section className="relative overflow-hidden px-4 pb-24 pt-20 md:px-6">
          {/* 라이너는 AI 회사 아이콘을 흩뿌린 배경 — 우리는 자료 종류 기호를 옅게 */}
          <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 h-[300px] select-none text-[40px] text-ink/5">
            <div className="flex justify-between px-10 pt-6"><span>⚖</span><span>§</span><span>📜</span><span>⚖</span><span>§</span><span>📜</span></div>
            <div className="flex justify-between px-24 pt-10"><span>§</span><span>⚖</span><span>📜</span><span>§</span><span>⚖</span></div>
          </div>
          <h1 className="relative text-center text-[30px] font-bold md:text-[40px]">필요한 만큼 근거를 확인하세요</h1>
          <p className="relative mt-3 text-center text-[16px] text-ink-2">판례·조문·해석례 검색과 시행일 확인을 한 요금제로</p>
          <PricingCards data={data} />
        </section>
        <section className="mx-auto max-w-[880px] px-4 pb-24 md:px-6">
          <h2 className="mb-10 text-center text-[28px] font-bold">자주 묻는 질문</h2>
          <Faq items={FAQ} />
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
