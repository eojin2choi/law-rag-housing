import { Fragment, type ReactNode } from "react";

// 답변용 작은 마크다운: ##·### 소제목, - 목록, **굵게**, [^n] 위첨자 인용. LLM 출력만 그리므로 HTML 은 받지 않는다.
export default function Markdown({ text, onCite }: { text: string; onCite: (n: number) => void }) {
  const blocks: ReactNode[] = [];
  let list: string[] = [];
  const flush = () => {
    if (list.length) blocks.push(<ul key={blocks.length} className="my-3 list-disc space-y-1.5 pl-5">{list.map((l, i) => <li key={i}>{inline(l, onCite)}</li>)}</ul>);
    list = [];
  };
  for (const raw of text.split("\n")) {
    const line = raw.trimEnd();
    const li = /^\s*[-*] (.*)$/.exec(line);
    if (li) { list.push(li[1]); continue; }
    flush();
    if (!line.trim()) continue;
    const h = /^(#{2,4}) (.*)$/.exec(line);
    if (h) blocks.push(<h3 key={blocks.length} className="mb-2 mt-6 text-[18px] font-bold first:mt-0">{inline(h[2], onCite)}</h3>);
    else blocks.push(<p key={blocks.length} className="my-3">{inline(line.replace(/^#\s/, ""), onCite)}</p>);
  }
  flush();
  return <div className="text-[16px] leading-[1.85] text-ink">{blocks}</div>;
}

function inline(s: string, onCite: (n: number) => void): ReactNode[] {
  return s.split(/(\*\*[^*]+\*\*|\[\^\d+\])/g).map((part, i) => {
    const cite = /^\[\^(\d+)\]$/.exec(part);
    if (cite) {
      const n = Number(cite[1]);
      return (
        <button key={i} onClick={() => onCite(n)} className="mx-0.5 rounded bg-brand-soft px-1 align-super text-[11px] font-semibold leading-none text-brand hover:bg-brand hover:text-brand-ink">
          {n}
        </button>
      );
    }
    if (part.startsWith("**")) return <strong key={i}>{part.slice(2, -2)}</strong>;
    return <Fragment key={i}>{part}</Fragment>;
  });
}
