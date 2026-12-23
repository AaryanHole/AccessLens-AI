import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

export type BadgeTone = "neutral" | "accent" | "ok" | "warn" | "danger" | "muted";

const TONES: Record<BadgeTone, string> = {
  neutral: "border-white/10 bg-white/[0.05] text-mist-300",
  accent: "border-accent-400/30 bg-accent-400/10 text-accent-200",
  ok: "border-ok-400/30 bg-ok-400/10 text-ok-400",
  warn: "border-moderate-400/30 bg-moderate-400/10 text-moderate-300",
  danger: "border-critical-400/30 bg-critical-400/10 text-critical-300",
  muted: "border-white/5 bg-transparent text-mist-500",
};

interface BadgeProps {
  tone?: BadgeTone;
  icon?: ReactNode;
  className?: string;
  children: ReactNode;
}

export function Badge({ tone = "neutral", icon, className, children }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5",
        "text-[11px] font-medium tracking-wide whitespace-nowrap",
        TONES[tone],
        className,
      )}
    >
      {icon}
      {children}
    </span>
  );
}
