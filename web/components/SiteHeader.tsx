import Link from "next/link";
import { SITE } from "@/lib/site";

// 라이너 상단 바 구조: 로고 왼쪽 · 메뉴 가운데 · 주 버튼 오른쪽, 높이 64
export default function SiteHeader() {
  return (
    <header className="sticky top-0 z-30 border-b border-transparent bg-white/90 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-[1200px] items-center justify-between px-4 md:px-6">
        <Link href="/" className="flex items-center gap-2 text-[17px] font-bold tracking-tight">
          <span className="grid h-7 w-7 place-items-center rounded-lg bg-brand text-[13px] text-brand-ink">근</span>
          {SITE.name}
        </Link>
        <nav className="hidden gap-8 text-[14px] text-ink-2 md:flex">
          <Link href="/#features" className="hover:text-ink">서비스 소개</Link>
          <Link href="/pricing" className="hover:text-ink">요금제</Link>
          <Link href="/#faq" className="hover:text-ink">자주 묻는 질문</Link>
        </nav>
        <Link href="/search" className="rounded-[10px] bg-brand px-4 py-2.5 text-[14px] font-semibold text-brand-ink hover:opacity-90">
          질문하기
        </Link>
      </div>
    </header>
  );
}
