import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

interface StatCardProps {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  icon?: ReactNode;
  tone?: "default" | "ok" | "warn" | "danger";
  className?: string;
}

const VALUE_TONE = {
  default: "text-mist-50",
  ok: "text-ok-400",
  warn: "text-moderate-300",
  danger: "text-critical-300",
} as const;

export function StatCard({ label, value, hint, icon, tone = "default", className }: StatCardProps) {
  return (
    <div
      className={cn(
        "rounded-2xl border border-white/[0.07] bg-ink-850/70 px-4 py-3.5",
        "shadow-[0_1px_0_0_rgb(255_255_255/0.03)_inset]",
        className,
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] font-medium uppercase tracking-[0.14em] text-mist-500">
          {label}
        </span>
        {icon ? <span className="text-mist-600">{icon}</span> : null}
      </div>
      <div className={cn("mt-2 text-lg font-semibold tracking-tight", VALUE_TONE[tone])}>{value}</div>
      {hint !== undefined ? <div className="mt-1 text-xs text-mist-500">{hint}</div> : null}
    </div>
  );
}
