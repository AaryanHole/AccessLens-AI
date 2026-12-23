import { BookOpen, Menu } from "lucide-react";
import { useLocation } from "react-router-dom";

import { API_DOCS_URL } from "@/api/client";
import { NAV_SECTIONS, SETTINGS_ITEM } from "@/lib/nav";
import { ApiStatusPill } from "@/components/system/ApiStatusPill";

function currentLabel(pathname: string): string {
  if (pathname === SETTINGS_ITEM.to) return SETTINGS_ITEM.label;
  if (pathname === "/scan") return "New scan";
  if (pathname.startsWith("/scans/")) return "Scan detail";
  if (pathname.startsWith("/issues/")) return "Issue detail";
  if (pathname === "/simulator") return "Experience Simulator";
  for (const section of NAV_SECTIONS) {
    for (const item of section.items) {
      const matches = item.end
        ? pathname === item.to
        : pathname === item.to || pathname.startsWith(`${item.to}/`);
      if (matches) return item.label;
    }
  }
  return "Not found";
}

interface TopBarProps {
  navOpen: boolean;
  onToggleNav: () => void;
}

export function TopBar({ navOpen, onToggleNav }: TopBarProps) {
  const { pathname } = useLocation();

  return (
    <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-4 border-b border-white/[0.06] bg-ink-950/80 px-4 backdrop-blur-md sm:px-6">
      <div className="flex min-w-0 items-center gap-2">
        <button
          type="button"
          onClick={onToggleNav}
          aria-expanded={navOpen}
          aria-controls="mobile-nav"
          className="al-focus flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-white/10 text-mist-300 transition hover:border-accent-400/40 hover:text-mist-50 lg:hidden"
        >
          <Menu className="h-4 w-4" aria-hidden="true" />
          <span className="sr-only">Toggle navigation</span>
        </button>
        <p className="truncate text-sm font-medium text-mist-200">{currentLabel(pathname)}</p>
      </div>
      <div className="flex items-center gap-3">
        <ApiStatusPill />
        <a
          href={API_DOCS_URL}
          target="_blank"
          rel="noreferrer"
          className="al-focus hidden h-8 items-center gap-1.5 rounded-lg border border-white/10 px-2.5 text-xs text-mist-400 transition hover:border-accent-400/40 hover:text-mist-100 sm:inline-flex"
        >
          <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
          API docs
        </a>
      </div>
    </header>
  );
}
