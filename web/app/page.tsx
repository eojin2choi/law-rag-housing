import Link from "next/link";
import Faq from "@/components/Faq";
import FeatureTabs from "@/components/FeatureTabs";
import HeroAsk from "@/components/HeroAsk";
import SiteFooter from "@/components/SiteFooter";
import SiteHeader from "@/components/SiteHeader";
import { SITE } from "@/lib/site";

// 랜딩 — liner.com/ko 섹션 순서를 따른다 (랜딩결제설계 2-2). 고객 로고 띠 → 실제 데이터 수치, 후기 → 예시 질문
export const revalidate = 3600;

type Stats = { cases: number; articles: number; interps: number; laws: number; updated: string };

async function getStats(): Promise<Stats | null> {
  try {
    const r = await fetch(`${process.env.BRAIN_URL ?? "http://127.0.0.1:8000"}/api/stats`, { next: { revalidate: 3600 } });
    return r.ok ? r.json() : null;
  } catch {
    return null; // brain 이 꺼져 있으면 수치 띠를 숨긴다 (지어낸 숫자를 쓰지 않는다)
  }
}

const CARDS = [
  { kicker: "보증금·대항력이 궁금할 때", title: "주택 임대차", q: "집주인이 바뀌었는데 보증금은 누구에게 돌려받나요?", tone: "bg-brand-soft" },
  { kicker: "권리금·계약갱신이 궁금할 때", title: "상가 임대차", q: "상가 권리금 회수를 임대인이 방해하면 손해배상을 받을 수 있나요?", tone: "bg-[#eef6f1]" },
  { kicker: "법이 곧 바뀌는지 궁금할 때", title: "개정 추적", q: "전세사기피해자로 결정되려면 어떤 요건이 필요한가요?", tone: "bg-future-soft" },
];

const FAQ: [string, string][] = [
  ["무료로 쓸 수 있나요?", "네. 지금은 무료로 질문할 수 있어요. 유료 요금제는 준비 중입니다."],
  ["어떤 자료로 답하나요?", "국가법령정보센터 Open API 로 받은 주택·상가 임대차 관련 법령, 대법원·하급심 판례, 법제처 법령해석례만 씁니다. 답의 문장마다 어느 자료에서 왔는지 번호로 밝혀요."],
  ["법률 상담인가요?", "아닙니다. 법령·판례 정보를 찾아 정리해 드리는 서비스이고 법률 자문이 아닙니다. 개별 사건은 변호사 등 전문가와 상담하세요."],
  ["얼마나 최신인가요?", "법령은 수집 시점의 현행 버전과 시행예정 버전을 함께 보관해요. 모든 조문 카드에 시행일과 시행 상태를 표시합니다."],
  ["근거를 못 찾으면 어떻게 되나요?", "지어내지 않고 근거를 찾지 못했다고 알려 드려요."],
];

export default async function Home() {
  const stats = await getStats();
  return (
    <>
      <SiteHeader />
      <main>
        {/* 히어로 */}
        <section className="mx-auto max-w-[1200px] px-4 pb-16 pt-20 text-center md:px-6 md:pt-28">
          <h1 className="text-[34px] font-bold leading-tight tracking-tight md:text-[50px]">{SITE.tagline}</h1>
          <p className="mx-auto mt-5 max-w-[640px] text-[17px] text-ink-2 md:text-[20px]">모든 답에 판례·조문 출처와 시행일을 붙입니다</p>
          <div className="mt-10"><HeroAsk examples={["계약갱신요구권은 몇 번까지?", "묵시적 갱신 후 해지", "전입신고와 대항력"]} /></div>
        </section>

        {/* 질문 유형 카드 3개 (라이너 제품 카드 자리) */}
        <section className="border-y border-line">
          <div className="mx-auto grid max-w-[1200px] md:grid-cols-3">
            {CARDS.map((c) => (
              <Link key={c.title} href={`/search?q=${encodeURIComponent(c.q)}`} className={`group relative overflow-hidden border-line p-8 md:border-r md:last:border-r-0 ${c.tone}`}>
                <div className="text-[14px] text-ink-2">{c.kicker}</div>
                <div className="mt-2 text-[30px] font-bold tracking-tight">{c.title}</div>
                <div className="mt-10 inline-flex items-center gap-1 rounded-full border border-ink/20 bg-white/70 px-4 py-2 text-[14px] group-hover:border-brand group-hover:text-brand">
                  예시로 시작하기 →
                </div>
              </Link>
            ))}
          </div>
        </section>

        {/* 데이터 수치 띠 (라이너 고객 로고 띠 자리) */}
        {stats && (
          <section className="bg-bg-soft py-14">
            <p className="text-center text-[14px] text-ink-3">공식 자료만으로 답합니다</p>
            <div className="mx-auto mt-6 grid max-w-[900px] grid-cols-2 gap-6 px-4 text-center md:grid-cols-4">
              {[["판례", stats.cases], ["조문", stats.articles], ["법령해석례", stats.interps], ["법령", stats.laws]].map(([k, v]) => (
                <div key={k as string}>
                  <div className="text-[30px] font-bold">{(v as number).toLocaleString()}</div>
                  <div className="mt-1 text-[13px] text-ink-3">{k}</div>
                </div>
              ))}
            </div>
          </section>
        )}

        <FeatureTabs />

        {/* 출처 원칙 (라이너 보안 섹션 자리, 어두운 배경) */}
        <section className="bg-dark py-24 text-white">
          <div className="mx-auto grid max-w-[1200px] gap-10 px-4 md:grid-cols-2 md:px-6">
            <div>
              <h2 className="text-[30px] font-bold leading-tight md:text-[38px]">믿을 수 있는 답을 위한 원칙</h2>
              <p className="mt-4 text-[16px] leading-7 text-white/70">{SITE.notice}</p>
            </div>
            <ul className="space-y-6">
              {[
                ["출처는 코드가 붙입니다", "AI 가 쓴 출처 표기를 믿지 않고, 실제 자료에서 판례 번호·조문·링크를 찾아 붙여요."],
                ["모든 조문에 시행 상태", "현행·시행예정·시행일을 표시하고, 곧 바뀌는 조문은 나란히 보여 줘요."],
                ["근거 없으면 답하지 않습니다", "자료에 없는 질문은 지어내지 않고 찾지 못했다고 알려 드려요."],
              ].map(([t, d]) => (
                <li key={t} className="border-l-2 border-white/30 pl-5">
                  <div className="text-[18px] font-semibold">{t}</div>
                  <div className="mt-1 text-[15px] leading-7 text-white/70">{d}</div>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* FAQ */}
        <section id="faq" className="mx-auto max-w-[880px] px-4 py-24 md:px-6">
          <h2 className="mb-10 text-center text-[30px] font-bold md:text-[38px]">자주 묻는 질문</h2>
          <Faq items={FAQ} />
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
