import { ArrowRight } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { cn } from "@/lib/cn";

type KpiTone = "default" | "critical" | "ok" | "warn" | "accent";

const VALUE_TONE: Record<KpiTone, string> = {
  default: "text-mist-50",
  critical: "text-critical-300",
  ok: "text-ok-400",
  warn: "text-moderate-300",
  accent: "text-accent-300",
};

interface KpiCardProps {
  label: string;
  value: ReactNode;
  hint: ReactNode;
  icon: ReactNode;
  to: string;
  /** Visually hidden suffix so the link says where it goes. */
  actionLabel: string;
  tone?: KpiTone;
}

export function KpiCard({
  label,
  value,
  hint,
  icon,
  to,
  actionLabel,
  tone = "default",
}: KpiCardProps) {
  return (
    <Link
      to={to}
      className="al-focus group flex flex-col justify-between rounded-xl border border-white/[0.07] bg-ink-850/80 p-3.5 transition hover:border-accent-400/35 hover:bg-ink-800/80"
    >
      <div className="flex items-start justify-between gap-2">
        <span className="text-[11px] font-medium text-mist-400">
          {label}
        </span>
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-white/[0.06] bg-white/[0.03] text-mist-400 transition group-hover:border-accent-400/25 group-hover:text-accent-300">
          {icon}
        </span>
      </div>
      <div className="mt-3 flex items-end justify-between gap-2">
        <span className={cn("text-2xl font-semibold tracking-tight tabular-nums", VALUE_TONE[tone])}>
          {value}
        </span>
        <ArrowRight
          aria-hidden="true"
          className="h-3.5 w-3.5 text-mist-600 transition group-hover:translate-x-0.5 group-hover:text-accent-300"
        />
      </div>
      <p className="mt-1.5 text-[11px] leading-snug text-mist-500">{hint}</p>
      <span className="sr-only">{actionLabel}</span>
    </Link>
  );
}
