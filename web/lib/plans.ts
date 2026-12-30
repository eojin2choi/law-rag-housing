import { readFileSync } from "fs";
import path from "path";

// 플랜·가격 단일 출처 = ../shared/plans.json (brain 도 같은 파일로 금액을 계산한다)
export type Plan = {
  id: string;
  name: string;
  tagline: string;
  highlight?: boolean;
  price: { month: number; year: number } | null;
  quota: string;
  features: string[];
  cta: string;
};
export type Plans = { currency: string; vat_included: boolean; yearly_discount_pct: number; plans: Plan[] };

export function loadPlans(): Plans {
  return JSON.parse(readFileSync(path.join(process.cwd(), "..", "shared", "plans.json"), "utf-8"));
}
