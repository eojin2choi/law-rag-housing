"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";

// 라이너 히어로는 버튼만 — 우리는 히어로에서 바로 질문한다 (랜딩결제설계 2-2)
export default function HeroAsk({ examples }: { examples: string[] }) {
  const [q, setQ] = useState("");
  const router = useRouter();
  const go = (text: string) => text.trim() && router.push(`/search?q=${encodeURIComponent(text.trim())}`);
  return (
    <div className="mx-auto w-full max-w-[680px]">
      <form
        onSubmit={(e) => { e.preventDefault(); go(q); }}
        className="flex items-center gap-2 rounded-2xl border border-line bg-white p-2 pl-5 shadow-[0_4px_24px_rgba(20,30,50,0.06)] focus-within:border-brand"
      >
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="예) 집주인이 바뀌었는데 보증금은 누구에게 돌려받나요?"
          className="h-11 flex-1 bg-transparent text-[16px] outline-none placeholder:text-ink-3"
        />
        <button className="h-11 rounded-xl bg-brand px-5 text-[15px] font-semibold text-brand-ink hover:opacity-90">질문하기</button>
      </form>
      <div className="mt-4 flex flex-wrap justify-center gap-2">
        {examples.map((e) => (
          <button key={e} onClick={() => go(e)} className="rounded-full border border-line bg-white px-3.5 py-1.5 text-[13px] text-ink-2 hover:border-brand hover:text-brand">
            {e}
          </button>
        ))}
      </div>
    </div>
  );
}
