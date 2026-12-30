"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import Markdown from "@/components/Markdown";
import SourceCard from "@/components/SourceCard";
import { ask } from "@/lib/ask";
import { SITE } from "@/lib/site";
import type { Card, Turn } from "@/lib/types";

// 라이너 앱 3분할: 왼쪽 아이콘 바(48) · 가운데 답변(본문 약 640) + 떠 있는 입력창 · 오른쪽 인용 출처(약 340) (빌드설계 2-2)
const STEP = { refine: "질문을 정리하는 중", search: "판례·조문을 찾는 중", answer: "근거로 답을 쓰는 중" } as const;
const TABS = [["all", "전체"], ["case", "판례"], ["law", "법령"], ["interp", "해석례"]] as const;
const VERDICT: Record<string, string> = { DIRECT: "근거에 직접 있음", INFERRED: "요건에 대입해 추론", NO_GROUNDS: "근거 없음", SEARCH_ONLY: "근거 검색만" };

export default function SearchApp() {
  const sp = useSearchParams();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [active, setActive] = useState<number>(-1);
  const [cite, setCite] = useState<string | null>(null);
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("all");
  const [sheet, setSheet] = useState(false);
  const started = useRef(false);
  const bottom = useRef<HTMLDivElement>(null);

  const patch = (i: number, p: Partial<Turn>) => setTurns((ts) => ts.map((t, j) => (j === i ? { ...t, ...p } : t)));

  const run = useCallback(
    async (question: string, opts: { confirm?: boolean } = {}) => {
      if (!question.trim() || busy) return;
      // 되묻기가 이어진 구간 전체를 재정제 기록으로 넘긴다 (brain 은 무상태). 처음 질문 → 되물음 → 답 → 되물음 → …
      const seg: Turn[] = [];
      for (let k = turns.length - 1; k >= 0 && turns[k].refine?.status === "NEED_INFO"; k--) seg.unshift(turns[k]);
      const last = seg[seg.length - 1];
      // 번호만 입력하면 직전 되물음의 선택지로 바꾼다
      const num = /^\s*(\d)\s*$/.exec(question);
      if (last && num && last.refine?.options?.[Number(num[1]) - 1]) question = last.refine.options[Number(num[1]) - 1];
      setBusy(true);
      setInput("");
      const history: { role: string; content: string }[] = [];
      if (!opts.confirm) for (const t of seg) history.push({ role: "user", content: t.q }, { role: "assistant", content: t.refine?.ask ?? "" });
      setTurns((ts) => [...ts, { q: question, cited: [], related: [] }]);
      const i = turns.length;
      setActive(i);
      setTab("all");
      try {
        await ask({ question, history, confirm: opts.confirm }, (ev, d) => {
          if (ev === "status") patch(i, { step: d.step });
          else if (ev === "refine") patch(i, { refine: d });
          else if (ev === "answer") patch(i, { answer: d });
          else if (ev === "sources") patch(i, { cited: d.cited, related: d.related });
          else if (ev === "error") patch(i, { error: d.message });
          else if (ev === "done") patch(i, { done: true });
        });
      } catch (e) {
        patch(i, { error: e instanceof Error ? e.message : String(e) });
      } finally {
        patch(i, { done: true });
        setBusy(false);
      }
    },
    [busy, turns],
  );

  useEffect(() => {
    const q = sp.get("q");
    if (q && !started.current) { started.current = true; run(q); }
  }, [sp, run]);
  // 중괄호로 감싸 아무것도 돌려주지 않는다 — Chrome 156 은 scrollIntoView 가 Promise 를 돌려줘서, 그대로 반환하면 React 가 정리 함수로 부르다 "u is not a function" (11-04)
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [turns]);

  const cur = turns[active];
  const cards: Card[] = cur ? [...cur.cited, ...cur.related] : [];
  const shown = cards.filter((c) => tab === "all" || c.kind === tab);
  const focus = (ti: number, c: Card) => {
    setActive(ti);
    setTab("all");
    setCite(`${c.kind}-${c.key}`);
    setSheet(true);
    setTimeout(() => document.getElementById(`src-${c.kind}-${c.key}`)?.scrollIntoView({ behavior: "smooth", block: "center" }), 50);
  };
  const onCite = (ti: number) => (n: number) => {
    const c = [...turns[ti].cited, ...turns[ti].related].find((x) => x.n === n);
    if (c) focus(ti, c);
  };

  return (
    <div className="flex h-screen overflow-hidden bg-white">
      {/* 왼쪽 아이콘 바 */}
      <aside className="hidden w-12 shrink-0 flex-col items-center gap-3 border-r border-line py-3 md:flex">
        <Link href="/" title={SITE.name} className="grid h-8 w-8 place-items-center rounded-lg bg-brand text-[13px] font-bold text-brand-ink">근</Link>
        <button title="새 질문" onClick={() => { setTurns([]); setActive(-1); }} className="grid h-8 w-8 place-items-center rounded-lg text-[20px] text-ink-2 hover:bg-bg-soft">+</button>
        <button title="기록 (준비 중)" disabled className="grid h-8 w-8 place-items-center rounded-lg text-ink-3">🕘</button>
        <button title="북마크 (준비 중)" disabled className="grid h-8 w-8 place-items-center rounded-lg text-ink-3">☆</button>
        <button title="관계 그래프 (준비 중)" disabled className="grid h-8 w-8 place-items-center rounded-lg text-ink-3">⋰</button>
      </aside>

      {/* 가운데 답변 */}
      <main className="relative flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 shrink-0 items-center justify-between border-b border-line px-4">
          <Link href="/" className="text-[15px] font-bold md:hidden">{SITE.name}</Link>
          <div className="hidden text-[13px] text-ink-3 md:block">{cur?.q ?? "새 질문"}</div>
          <div className="flex gap-2 text-[13px]">
            <button onClick={() => setSheet(true)} className="rounded-md border border-line px-2.5 py-1 lg:hidden">출처 {cards.length || ""}</button>
            <Link href="/pricing" className="rounded-md border border-line px-2.5 py-1">요금제</Link>
          </div>
        </header>

        <div className="flex-1 overflow-y-auto">
          <div className="mx-auto max-w-[680px] px-4 pb-40 pt-8">
            {turns.length === 0 && <Empty onPick={run} />}
            {/* 섹션을 누르면 그 차례를 보지만, 새 질문을 보내는 버튼은 stopPropagation — 안 막으면 run 이 고른 새 차례를 섹션 클릭이 되돌려 출처 패널이 빈다 (11-04) */}
            {turns.map((t, ti) => (
              <section key={ti} onClick={() => setActive(ti)} className={`mb-12 ${ti === active ? "" : "opacity-80"}`}>
                <h2 className="text-[24px] font-bold leading-snug">{t.q}</h2>
                {t.refine?.status === "COMPLETE" && ((t.refine.question && t.refine.question !== t.q) || !!t.answer?.chain?.length) && (
                  <details className="mt-3 rounded-lg bg-bg-soft px-3 py-2 text-[13px] text-ink-2">
                    <summary className="cursor-pointer select-none">추론 과정</summary>
                    <div className="mt-2 space-y-1">
                      <div>정리한 질문: {t.refine.question}</div>
                      {!!t.refine.keywords?.length && <div>검색어: {t.refine.keywords.join(", ")}</div>}
                      {t.answer && <div>판정: {VERDICT[t.answer.verdict] ?? t.answer.verdict}</div>}
                      {!!t.answer?.chain?.length && (
                        <ol className="mt-1 list-decimal space-y-0.5 pl-4">{t.answer.chain.map((c, k) => <li key={k}>{c}</li>)}</ol>
                      )}
                    </div>
                  </details>
                )}
                {!t.done && <div className="mt-6 animate-pulse text-[14px] text-ink-3">{STEP[(t.step as keyof typeof STEP) ?? "refine"] ?? "처리 중"}…</div>}
                {t.error && <div className="mt-6 rounded-lg bg-red-50 p-3 text-[14px] text-red-700">{t.error}</div>}

                {t.refine?.status === "NEED_INFO" && (
                  <div className="mt-6 rounded-xl border border-line p-5">
                    <div className="text-[15px] font-semibold">{t.refine.ask}</div>
                    <div className="mt-3 space-y-2">
                      {t.refine.options?.map((o, k) => (
                        <button key={o} disabled={ti !== turns.length - 1} onClick={(e) => { e.stopPropagation(); run(o); }}className="flex w-full items-center gap-3 rounded-xl border border-line px-4 py-2.5 text-left text-[14px] hover:border-brand hover:text-brand disabled:opacity-50">
                          <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-brand-soft text-[12px] font-semibold text-brand">{k + 1}</span>{o}
                        </button>
                      ))}
                      <div className="flex items-center justify-between pt-1 text-[12px] text-ink-3">
                        <span>번호를 입력하거나 눌러서 고르세요. 다른 상황이면 직접 적어 주세요.</span>
                        <button onClick={(e) => { e.stopPropagation(); run(t.q, { confirm: true }); }} className="underline">이대로 검색</button>
                      </div>
                    </div>
                  </div>
                )}

                {/* 근거를 답보다 먼저 (사용자 10-30). 번호 = 본문 [n] = 오른쪽 카드 번호 */}
                {t.cited.length + t.related.length > 0 && (
                  <details open={!t.answer} className="mt-5 rounded-xl border border-line bg-bg-soft px-4 py-3">
                    <summary className="cursor-pointer select-none text-[13px] font-semibold text-ink-2">찾은 근거 {t.cited.length + t.related.length}건 — 이 자료로만 답합니다</summary>
                    <ol className="mt-2 space-y-1 text-[13px] text-ink-2">
                      {[...t.cited, ...t.related].sort((x, y) => (x.n ?? 99) - (y.n ?? 99)).map((c) => (
                        <li key={c.kind + c.key}>
                          <button onClick={() => focus(ti, c)} className="text-left hover:text-brand">
                            <span className="mr-1 font-semibold text-brand">{c.n}</span>{c.title} <span className="text-ink-3">{c.date ?? c.versions?.map((v) => `${v.status} ${v.efyd}`).join(" · ")}</span>
                          </button>
                        </li>
                      ))}
                    </ol>
                  </details>
                )}

                {t.answer && (
                  <div className="mt-6">
                    {t.answer.verdict === "INFERRED" && <div className="mb-3 inline-block rounded-full bg-future-soft px-2.5 py-0.5 text-[12px] text-future">근거의 요건을 질문에 대입한 답입니다</div>}
                    <Markdown text={t.answer.markdown} onCite={onCite(ti)} />
                    <p className="mt-6 text-[12px] text-ink-3">{SITE.notice}</p>
                    {!!t.answer.followups.length && (
                      <div className="mt-6 border-t border-line pt-4">
                        <div className="text-[13px] font-semibold text-ink-2">이어서 물어보기</div>
                        {t.answer.followups.map((f) => (
                          <button key={f} onClick={(e) => { e.stopPropagation(); run(f); }}className="mt-2 block w-full rounded-lg border border-line px-4 py-2.5 text-left text-[14px] hover:border-brand">{f} →</button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </section>
            ))}
            <div ref={bottom} />
          </div>
        </div>

        {/* 떠 있는 입력창 */}
        <div className="pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-white via-white to-transparent pb-5 pt-10">
          <form onSubmit={(e) => { e.preventDefault(); run(input); }} className="pointer-events-auto mx-auto flex max-w-[680px] items-center gap-2 rounded-2xl border border-line bg-white p-2 pl-4 shadow-[0_6px_30px_rgba(20,30,50,0.08)] focus-within:border-brand mx-4 md:mx-auto">
            <input value={input} onChange={(e) => setInput(e.target.value)} placeholder={turns.length ? "이어서 질문하기" : "임대차에 관해 무엇이든 물어보세요"} className="h-10 flex-1 bg-transparent text-[15px] outline-none placeholder:text-ink-3" />
            <button disabled={busy} className="grid h-10 w-10 place-items-center rounded-xl bg-brand text-brand-ink disabled:opacity-40">↑</button>
          </form>
        </div>
      </main>

      {/* 오른쪽 인용 출처 — 데스크톱 패널 / 모바일 아래에서 올라오는 시트 */}
      <aside className={`fixed inset-x-0 bottom-0 z-40 flex max-h-[75vh] flex-col rounded-t-2xl border-t border-line bg-bg-soft shadow-2xl transition-transform lg:static lg:z-auto lg:max-h-none lg:w-[360px] lg:translate-y-0 lg:rounded-none lg:border-l lg:border-t-0 lg:shadow-none ${sheet ? "translate-y-0" : "translate-y-full"}`}>
        <div className="flex items-center justify-between px-4 pt-3">
          <div className="text-[14px] font-semibold">인용 출처 {cards.length > 0 && <span className="text-ink-3">{cards.length}</span>}</div>
          <button onClick={() => setSheet(false)} className="text-[20px] text-ink-3 lg:hidden">×</button>
        </div>
        <div className="flex gap-1 px-4 pt-3">
          {TABS.map(([id, label]) => (
            <button key={id} onClick={() => setTab(id)} className={`rounded-full px-3 py-1 text-[12px] ${tab === id ? "bg-ink text-white" : "text-ink-2 hover:bg-white"}`}>{label}</button>
          ))}
        </div>
        <div className="flex-1 space-y-3 overflow-y-auto p-4">
          {shown.length === 0 && <div className="pt-10 text-center text-[13px] text-ink-3">질문하면 근거가 여기에 나옵니다</div>}
          {cur && cur.cited.length > 0 && tab === "all" && <div className="text-[12px] font-semibold text-ink-3">답에 쓴 근거</div>}
          {shown.map((c, i) => (
            <div key={c.kind + c.key}>
              {tab === "all" && cur && i === cur.cited.length && <div className="mb-3 mt-2 text-[12px] font-semibold text-ink-3">관련 근거</div>}
              <SourceCard c={c} active={cite === `${c.kind}-${c.key}`} />
            </div>
          ))}
        </div>
      </aside>
    </div>
  );
}

function Empty({ onPick }: { onPick: (q: string) => void }) {
  const [ex, setEx] = useState<string[]>([]);
  useEffect(() => { fetch("/api/suggest").then((r) => r.json()).then(setEx).catch(() => setEx([])); }, []);
  return (
    <div className="pt-[18vh] text-center">
      <h1 className="text-[28px] font-bold">무엇이 궁금하세요?</h1>
      <p className="mt-2 text-[15px] text-ink-2">판례·조문·해석례에서 근거를 찾아 답합니다</p>
      <div className="mt-8 space-y-2">
        {ex.map((e) => (
          <button key={e} onClick={() => onPick(e)} className="block w-full rounded-xl border border-line px-4 py-3 text-left text-[14px] hover:border-brand">{e}</button>
        ))}
      </div>
    </div>
  );
}
