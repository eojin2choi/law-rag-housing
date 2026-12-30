"use client";
import { useState } from "react";
import type { Card } from "@/lib/types";

const ICON = { case: "⚖", law: "📜", interp: "🏛" } as const;
const KIND = { case: "판례", law: "법령", interp: "해석례" } as const;

// 라이너 Cited sources 카드 구조 + 조문 시간 축 배지 (빌드설계 2-3)
export default function SourceCard({ c, active }: { c: Card; active?: boolean }) {
  const [copied, setCopied] = useState(false);
  const [open, setOpen] = useState(false);
  const cur = c.versions?.[0];
  const fut = c.versions?.slice(1) ?? [];
  const copy = async () => {
    await navigator.clipboard.writeText(`${c.title}${c.date ? ` (${c.date})` : ""} ${c.url}`);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return (
    <div id={`src-${c.kind}-${c.key}`} className={`rounded-xl border bg-white p-4 transition ${active ? "border-brand ring-2 ring-brand/20" : "border-line"}`}>
      <div className="flex items-start gap-2">
        {c.n && <span className="mt-0.5 grid h-5 min-w-5 place-items-center rounded bg-brand-soft px-1 text-[11px] font-semibold text-brand">{c.n}</span>}
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5 text-[12px] text-ink-3"><span>{ICON[c.kind]}</span>{KIND[c.kind]}{c.date && <> · {c.date}</>}</div>
          <div className="mt-0.5 text-[14px] font-semibold leading-snug">{c.title}</div>
        </div>
      </div>
      {cur && (
        <div className="mt-2 flex flex-wrap gap-1.5 text-[11px]">
          <span className={`rounded-full px-2 py-0.5 ${cur.status === "현행" ? "bg-brand-soft text-brand" : "bg-future-soft text-future"}`}>
            {cur.status} · {cur.efyd} 시행{cur.dday != null && ` (D-${cur.dday})`}
          </span>
          {fut.map((v) => (
            <span key={v.efyd} className="rounded-full bg-future-soft px-2 py-0.5 text-future">시행예정 · {v.efyd} (D-{v.dday})</span>
          ))}
        </div>
      )}
      <div className="mt-3 line-clamp-6 border-l-2 border-brand pl-3 text-[13px] leading-6 text-ink-2">{c.quote}</div>
      {fut.length > 0 && (
        <div className="mt-2">
          <button onClick={() => setOpen(!open)} className="text-[12px] text-future">{open ? "▾" : "▸"} 시행예정 조문 나란히 보기</button>
          {open && fut.map((v) => (
            <div key={v.efyd} className="mt-2 border-l-2 border-future pl-3 text-[13px] leading-6 text-ink-2">
              <div className="text-[11px] text-future">{v.efyd} 시행 · {v.promulgated} 공포</div>{v.body}
            </div>
          ))}
        </div>
      )}
      <div className="mt-3 flex gap-2 text-[12px]">
        <a href={c.url} target="_blank" rel="noreferrer" className="rounded-md border border-line px-2.5 py-1 hover:border-ink-3">원문 보기 ↗</a>
        <button onClick={copy} className="rounded-md border border-line px-2.5 py-1 hover:border-ink-3">{copied ? "복사됨" : "인용 복사"}</button>
      </div>
    </div>
  );
}
