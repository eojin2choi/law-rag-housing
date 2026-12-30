export type Version = { status: "현행" | "시행예정"; efyd: string; promulgated: string; body: string; dday: number | null };
export type Card = {
  kind: "case" | "law" | "interp";
  key: string;
  title: string;
  date?: string;
  quote: string;
  url: string;
  n?: number; // 본문 위첨자 번호 (인용된 카드만)
  versions?: Version[];
  holdings?: string;
  question?: string;
};
export type Refine = { status: "COMPLETE" | "NEED_INFO"; question?: string; keywords?: string[]; ask?: string; options?: string[] };
export type Answer = { verdict: string; markdown: string; followups: string[]; chain?: string[] };
export type Turn = {
  q: string;
  step?: string;
  refine?: Refine;
  answer?: Answer;
  cited: Card[];
  related: Card[];
  error?: string;
  done?: boolean;
};
