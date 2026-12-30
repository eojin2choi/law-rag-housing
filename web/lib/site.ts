// 서비스 이름·문구는 아직 미정 (랜딩결제설계 6장 1번) — 정해지면 여기만 바꾼다.
export const SITE = {
  name: "근거노트",
  nameNote: "가칭",
  tagline: "판례와 조문으로 답하는 임대차 AI",
  description: "모든 답에 판례·조문 출처와 시행일을 붙입니다. 주택·상가 임대차 법령 정보 검색.",
  notice: "이 서비스의 답은 법령·판례 정보 제공이며 법률 자문이 아닙니다. 개별 사건은 변호사 등 전문가와 상담하세요.",
};

export const PAYMENTS_ENABLED = process.env.NEXT_PUBLIC_PAYMENTS_ENABLED === "true";
