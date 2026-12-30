"use client";
import { useState } from "react";

export default function Faq({ items }: { items: [string, string][] }) {
  const [open, setOpen] = useState<number | null>(0);
  return (
    <div className="divide-y divide-line border-y border-line">
      {items.map(([q, a], i) => (
        <div key={q}>
          <button onClick={() => setOpen(open === i ? null : i)} className="flex w-full items-center justify-between py-5 text-left text-[16px] font-semibold">
            {q}
            <span className="ml-4 text-[20px] font-light text-ink-3">{open === i ? "−" : "+"}</span>
          </button>
          {open === i && <p className="pb-5 text-[15px] leading-7 text-ink-2">{a}</p>}
        </div>
      ))}
    </div>
  );
}
