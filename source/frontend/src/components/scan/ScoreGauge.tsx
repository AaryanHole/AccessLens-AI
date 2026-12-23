import type { ScanCounts } from "@/api/types";
import { cn } from "@/lib/cn";

interface ScoreGaugeProps {
  score: number | null;
  counts: ScanCounts;
  className?: string;
  caption?: string;
}

function band(score: number): { label: string; tone: string; ring: string } {
  if (score >= 90) return { label: "Strong", tone: "text-ok-400", ring: "stroke-ok-400" };
  if (score >= 70)
    return { label: "Needs attention", tone: "text-moderate-300", ring: "stroke-moderate-400" };
  if (score >= 50)
    return { label: "Poor", tone: "text-serious-400", ring: "stroke-serious-400" };
  return { label: "Critical", tone: "text-critical-300", ring: "stroke-critical-400" };
}

export function ScoreGauge({ score, counts, className, caption }: ScoreGaugeProps) {
  const value = score ?? 0;
  const radius = 46;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (Math.min(100, Math.max(0, value)) / 100) * circumference;
  const state = band(value);

  return (
    <div className={cn("flex items-center gap-5", className)}>
      <div className="relative h-32 w-32 shrink-0">
        <svg viewBox="0 0 112 112" className="h-full w-full -rotate-90" aria-hidden="true">
          <circle
            cx="56"
            cy="56"
            r={radius}
            fill="none"
            strokeWidth="9"
            className="stroke-white/[0.06]"
          />
          {score !== null ? (
            <circle
              cx="56"
              cy="56"
              r={radius}
              fill="none"
              strokeWidth="9"
              strokeLinecap="round"
              strokeDasharray={circumference}
              strokeDashoffset={offset}
              className={state.ring}
            />
          ) : null}
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <span className={cn("text-3xl font-semibold tracking-tight", state.tone)}>
            {score === null ? "—" : score}
          </span>
          <span className="text-[10px] uppercase tracking-[0.16em] text-mist-600">/ 100</span>
        </div>
      </div>

      <div className="min-w-0">
        <p className={cn("text-sm font-semibold", state.tone)}>
          {score === null ? "Not scored yet" : state.label}
        </p>
        <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
          <div className="flex items-center justify-between gap-2">
            <dt className="text-mist-500">Critical</dt>
            <dd className="tabular-nums text-critical-300">{counts.critical}</dd>
          </div>
          <div className="flex items-center justify-between gap-2">
            <dt className="text-mist-500">Serious</dt>
            <dd className="tabular-nums text-serious-300">{counts.serious}</dd>
          </div>
          <div className="flex items-center justify-between gap-2">
            <dt className="text-mist-500">Moderate</dt>
            <dd className="tabular-nums text-moderate-300">{counts.moderate}</dd>
          </div>
          <div className="flex items-center justify-between gap-2">
            <dt className="text-mist-500">Minor</dt>
            <dd className="tabular-nums text-minor-300">{counts.minor}</dd>
          </div>
        </dl>
        <p className="mt-3 max-w-xs text-[11px] leading-relaxed text-mist-600">
          {caption ??
            "AccessLens Health Score — an internal indicator of automated findings, not a WCAG certification or a substitute for manual testing."}
        </p>
      </div>
    </div>
  );
}
