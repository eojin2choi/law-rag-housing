"use client";
import Link from "next/link";
import { useState } from "react";

// 라이너 "어떤 일을 끝내고 싶으세요?" 탭 + 제품별 블록(문제 → 해결 3줄 → 데모 → 후기) 구조.
// 후기 자리는 지어내지 않고 예시 질문으로 바꾼다 (랜딩결제설계 2-1)
const TABS = [
  {
    id: "case", label: "판례", kicker: "판례를 찾을 때",
    problem: "비슷한 사건의 판례를 찾아도, 내 상황에 맞는지 모르겠다면?",
    solve: "판시사항과 판결요지로 바로 확인하세요",
    points: ["질문과 가까운 대법원·하급심 판례를 찾아요", "판결요지 문장을 그대로 인용해 보여 줘요", "판례가 인용한 조문까지 한 번에 따라가요"],
    examples: ["상가 권리금 회수를 임대인이 방해하면?", "전입신고 주소가 등기부와 다르면 대항력은?", "임대인이 바뀌면 보증금 반환 의무자는?"],
  },
  {
    id: "law", label: "조문·시행일", kicker: "법이 바뀌었는지 확인할 때",
    problem: "찾은 조문이 지금도 그대로인지, 곧 바뀌는지 헷갈린다면?",
    solve: "현행과 시행예정 조문을 나란히 보세요",
    points: ["모든 조문에 시행 상태와 시행일을 붙여요", "시행예정 개정이 있으면 D-day 와 함께 나란히 보여 줘요", "공포일·시행일을 원문 링크와 함께 확인해요"],
    examples: ["전세사기피해자 결정 요건은?", "계약갱신요구권은 몇 번까지?", "소액임차인 최우선변제 금액 기준은?"],
  },
  {
    id: "interp", label: "해석례", kicker: "정부 해석이 궁금할 때",
    problem: "법조문만으로는 애매한 부분이 남는다면?",
    solve: "법제처 법령해석례로 기준을 확인하세요",
    points: ["관련 법령해석례의 질의와 회답을 보여 줘요", "어느 기관이 언제 회신했는지 밝혀요", "해석례가 다룬 조문으로 이어 봐요"],
    examples: ["법인 임차인도 보호 대상인가요?", "공공임대 재계약에는 어떤 법이 적용되나요?", "임대사업자 의무는 언제부터?"],
  },
];

export default function FeatureTabs() {
  const [cur, setCur] = useState(TABS[0].id);
  const t = TABS.find((x) => x.id === cur)!;
  return (
    <section id="features" className="mx-auto max-w-[1200px] px-4 py-24 md:px-6">
      <h2 className="text-center text-[30px] font-bold leading-tight md:text-[38px]">어떤 걸 확인하고 싶으세요?</h2>
      <p className="mt-3 text-center text-[17px] text-ink-2">자료 종류에 맞춰 근거를 찾아 드려요</p>
      <div className="mx-auto mt-10 flex w-fit rounded-full bg-bg-soft p-1">
        {TABS.map((x) => (
          <button
            key={x.id}
            onClick={() => setCur(x.id)}
            className={`rounded-full px-5 py-2 text-[15px] font-medium transition ${cur === x.id ? "bg-white text-ink shadow-sm" : "text-ink-3"}`}
          >
            {x.label}
          </button>
        ))}
      </div>

      <div className="mt-12 grid gap-10 md:grid-cols-[1fr_1.1fr] md:items-center">
        <div>
          <div className="text-[14px] font-semibold text-brand">{t.kicker}</div>
          <h3 className="mt-2 text-[26px] font-bold leading-snug">{t.problem}</h3>
          <h4 className="mt-8 text-[18px] font-semibold">{t.solve}</h4>
          <ul className="mt-4 space-y-3 text-[15px] text-ink-2">
            {t.points.map((p) => (
              <li key={p} className="flex gap-2"><span className="mt-[9px] h-1.5 w-1.5 shrink-0 rounded-full bg-brand" />{p}</li>
            ))}
          </ul>
          <div className="mt-8 flex gap-3">
            <Link href="/search" className="rounded-[10px] bg-brand px-5 py-3 text-[15px] font-semibold text-brand-ink">바로 질문하기</Link>
          </div>
        </div>
        <DemoCard tab={t.id} />
      </div>

      <div className="mt-12 grid gap-4 md:grid-cols-3">
        {t.examples.map((e) => (
          <Link key={e} href={`/search?q=${encodeURIComponent(e)}`} className="rounded-2xl border border-line bg-white p-6 hover:border-brand">
            <div className="text-[13px] text-ink-3">예시 질문</div>
            <div className="mt-2 text-[16px] font-semibold leading-snug">“{e}”</div>
            <div className="mt-4 text-[13px] text-brand">눌러서 바로 확인 →</div>
          </Link>
        ))}
      </div>
    </section>
  );
}

// 실제 답변 화면 캡처 자리. 화면이 굳으면 /search 캡처로 바꾼다
function DemoCard({ tab }: { tab: string }) {
  return (
    <div className="rounded-2xl border border-line bg-bg-soft p-5">
      <div className="rounded-xl bg-white p-5 shadow-sm">
        <div className="text-[13px] text-ink-3">답변</div>
        <p className="mt-2 text-[15px] leading-7">
          임차인이 주택의 인도와 주민등록을 마치면 그다음 날부터 제3자에게 대항력이 생깁니다<sup className="mx-0.5 rounded bg-brand-soft px-1 text-[11px] text-brand">1</sup>.
          임대주택의 양수인은 임대인의 지위를 승계합니다<sup className="mx-0.5 rounded bg-brand-soft px-1 text-[11px] text-brand">2</sup>.
        </p>
      </div>
      <div className="mt-3 rounded-xl border border-line bg-white p-4">
        <div className="flex items-center gap-2 text-[13px] font-semibold">
          <span className="rounded bg-brand-soft px-1.5 text-brand">1</span>
          {tab === "case" ? "대법원 · 판결요지" : tab === "interp" ? "법제처 법령해석" : "주택임대차보호법 제3조"}
        </div>
        <div className="mt-2 flex gap-2 text-[12px]">
          <span className="rounded-full bg-brand-soft px-2 py-0.5 text-brand">현행 · 시행일 표시</span>
          {tab === "law" && <span className="rounded-full bg-future-soft px-2 py-0.5 text-future">시행예정 · D-day</span>}
        </div>
        <div className="mt-2 border-l-2 border-brand pl-3 text-[13px] leading-6 text-ink-2">원문 문장을 그대로 인용해 보여 줍니다.</div>
      </div>
    </div>
  );
}
