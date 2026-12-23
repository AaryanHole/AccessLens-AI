import { NavLink } from "react-router-dom";

import { APP_VERSION, CURRENT_PHASE, HONESTY_SHORT, NAV_SECTIONS, SETTINGS_ITEM } from "@/lib/nav";
import { cn } from "@/lib/cn";
import { Badge } from "@/components/ui";

function navLinkClass({ isActive }: { isActive: boolean }): string {
  return cn(
    "al-focus group flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm transition",
    isActive
      ? "bg-white/[0.07] font-semibold text-mist-50 shadow-[inset_0_0_0_1px_rgb(255_255_255/0.07)]"
      : "text-mist-400 hover:bg-white/[0.04] hover:text-mist-200",
  );
}

interface SidebarProps {
  /** Called after a navigation link is followed (used to close the mobile menu). */
  onNavigate?: () => void;
}

export function Sidebar({ onNavigate }: SidebarProps) {
  return (
    <nav aria-label="Primary" className="flex h-full flex-col gap-6 p-4">
      <div className="flex items-center gap-2.5 px-1">
        <div
          aria-hidden="true"
          className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-accent-300 to-iris-500 text-sm font-black text-ink-950"
        >
          AL
        </div>
        <div className="leading-tight">
          <p className="text-sm font-semibold text-mist-50">AccessLens AI</p>
          <p className="text-[11px] text-mist-500">Accessibility intelligence</p>
        </div>
      </div>

      <div className="flex-1 space-y-5 overflow-y-auto">
        {NAV_SECTIONS.map((section) => (
          <div key={section.label}>
            <p className="px-3 pb-1.5 text-[10px] font-semibold uppercase tracking-[0.18em] text-mist-600">
              {section.label}
            </p>
            <ul className="space-y-0.5">
              {section.items.map((item) => {
                const Icon = item.icon;
                return (
                  <li key={item.to}>
                    <NavLink
                      to={item.to}
                      end={item.end}
                      className={navLinkClass}
                      onClick={onNavigate}
                    >
                      <Icon aria-hidden="true" className="h-4 w-4 shrink-0 opacity-80" />
                      <span className="flex-1 truncate">{item.label}</span>
                      {item.phase > CURRENT_PHASE ? (
                        <span className="shrink-0 font-mono text-[10px] text-mist-600">
                          P{item.phase}
                        </span>
                      ) : null}
                    </NavLink>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>

      <div className="space-y-3 border-t border-white/[0.06] pt-3">
        <NavLink to={SETTINGS_ITEM.to} className={navLinkClass} onClick={onNavigate}>
          <SETTINGS_ITEM.icon aria-hidden="true" className="h-4 w-4 shrink-0 opacity-80" />
          <span className="flex-1">{SETTINGS_ITEM.label}</span>
        </NavLink>
        <div className="px-3">
          <Badge tone="muted" className="font-mono">
            v{APP_VERSION}
          </Badge>
          <p className="mt-2 text-[10px] leading-relaxed text-mist-600">{HONESTY_SHORT}</p>
        </div>
      </div>
    </nav>
  );
}
