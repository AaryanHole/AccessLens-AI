import { cn } from "@/lib/cn";

export type StatusTone = "ok" | "warn" | "danger" | "idle";

const DOT: Record<StatusTone, string> = {
  ok: "bg-ok-400 shadow-[0_0_0_3px_rgb(88_224_160/0.14)]",
  warn: "bg-moderate-400 shadow-[0_0_0_3px_rgb(255_212_121/0.14)]",
  danger: "bg-critical-400 shadow-[0_0_0_3px_rgb(255_107_129/0.14)]",
  idle: "bg-mist-600 shadow-[0_0_0_3px_rgb(76_91_113/0.16)]",
};

interface StatusDotProps {
  tone: StatusTone;
  pulse?: boolean;
  className?: string;
}

/**
 * Purely decorative: every caller also renders a text label, so the dot is
 * hidden from assistive technology.
 */
export function StatusDot({ tone, pulse = false, className }: StatusDotProps) {
  return (
    <span aria-hidden="true" className={cn("relative inline-flex h-2 w-2", className)}>
      {pulse ? (
        <span className={cn("absolute inset-0 animate-ping rounded-full opacity-60", DOT[tone])} />
      ) : null}
      <span className={cn("relative inline-flex h-2 w-2 rounded-full", DOT[tone])} />
    </span>
  );
}
