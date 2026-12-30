import { Suspense } from "react";
import SearchApp from "@/components/SearchApp";
import { SITE } from "@/lib/site";

export const metadata = { title: `질문하기 | ${SITE.name}` };

export default function SearchPage() {
  return (
    <Suspense>
      <SearchApp />
    </Suspense>
  );
}
