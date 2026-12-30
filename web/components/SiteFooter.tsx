import Link from "next/link";
import { SITE } from "@/lib/site";

// 라이너 푸터 구조(링크 열 + 사업자 정보). 사업자 정보는 유료화 전 등록 후 채운다 (랜딩결제설계 4-5)
export default function SiteFooter() {
  return (
    <footer className="border-t border-line bg-bg-soft">
      <div className="mx-auto grid max-w-[1200px] gap-10 px-4 py-12 md:grid-cols-4 md:px-6">
        <div>
          <div className="text-[15px] font-bold">{SITE.name}</div>
          <p className="mt-2 text-[13px] leading-6 text-ink-3">{SITE.tagline}</p>
        </div>
        <FooterCol title="서비스" links={[["질문하기", "/search"], ["요금제", "/pricing"], ["자주 묻는 질문", "/#faq"]]} />
        <FooterCol title="자료" links={[["국가법령정보센터", "https://www.law.go.kr"], ["법제처 법령해석", "https://www.moleg.go.kr"]]} />
        <FooterCol title="약관" links={[["이용약관", "/terms"], ["개인정보처리방침", "/privacy"]]} />
      </div>
      <div className="mx-auto max-w-[1200px] border-t border-line px-4 py-6 text-[12px] leading-6 text-ink-3 md:px-6">
        <p>{SITE.notice}</p>
        <p>운영자 정보: 서비스 준비 중 · 사업자 정보는 등록 후 표시합니다.</p>
        <p>법령·판례 원문 출처: 국가법령정보센터 Open API</p>
      </div>
    </footer>
  );
}

function FooterCol({ title, links }: { title: string; links: [string, string][] }) {
  return (
    <div>
      <div className="text-[13px] font-semibold text-ink-2">{title}</div>
      <ul className="mt-3 space-y-2 text-[13px] text-ink-3">
        {links.map(([t, h]) => (
          <li key={h}>
            <Link href={h} className="hover:text-ink">{t}</Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
