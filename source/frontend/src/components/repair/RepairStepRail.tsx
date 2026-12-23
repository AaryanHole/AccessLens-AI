import { Check } from "lucide-react";

import { cn } from "@/lib/cn";

export const STEP_KEYS = [
  "select",
  "understand",
  "generate",
  "review",
  "safety",
  "preview",
  "apply",
  "verify",
] as const;

export type StepKey = (typeof STEP_KEYS)[number];

export const STEP_LABELS: Record<StepKey, string> = {
  select: "Select issue",
  understand: "Understand",
  generate: "Generate fix",
  review: "Review code",
  safety: "Safety & confidence",
  preview: "Preview",
  apply: "Apply to sandbox",
  verify: "Verify",
};

export function scrollToStep(key: StepKey): void {
  const node = document.getElementById(`repair-step-${key}`);
  if (!node) return;
  node.scrollIntoView({ behavior: "smooth", block: "start" });
  node.focus({ preventScroll: true });
}

export function RepairStepRail({
  done,
  current,
  verifyOutcome,
}: {
  done: Record<StepKey, boolean>;
  current: StepKey;
  verifyOutcome: string | null;
}) {
  const doneCount = STEP_KEYS.filter((key) => done[key]).length;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-accent-300">
          Step {STEP_KEYS.indexOf(current) + 1} of 8 · {STEP_LABELS[current]}
        </p>
        <p className="text-[11px] text-mist-500">{doneCount} of 8 done</p>
      </div>
      <div
        className="h-1.5 overflow-hidden rounded-full bg-white/[0.06]"
        role="progressbar"
        aria-label="Repair progress"
        aria-valuemin={0}
        aria-valuemax={8}
        aria-valuenow={doneCount}
      >
        <div
          className="h-full rounded-full bg-accent-400 transition-[width]"
          style={{ width: `${(doneCount / 7) * 100}%` }}
        />
      </div>
      <ol className="flex flex-wrap gap-1.5">
        {STEP_KEYS.map((key) => {
          const isDone = done[key];
          const isCurrent = key === current;
          const failedCheck =
            key === "verify" && isDone && (verifyOutcome === "fail" || verifyOutcome === "error");
          const partialCheck = key === "verify" && isDone && verifyOutcome === "partial";
          return (
            <li key={key}>
              <button
                type="button"
                onClick={() => scrollToStep(key)}
                aria-current={isCurrent ? "step" : undefined}
                className={cn(
                  "al-focus inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] transition",
                  failedCheck
                    ? "border-critical-500/40 bg-critical-500/10 text-critical-300"
                    : partialCheck
                      ? "border-moderate-500/40 bg-moderate-500/10 text-moderate-300"
                      : isCurrent
                        ? "border-accent-400/50 bg-accent-400/12 text-accent-200"
                        : isDone
                          ? "border-ok-400/30 bg-ok-400/10 text-ok-400"
                          : "border-white/[0.08] bg-white/[0.02] text-mist-500 hover:text-mist-200",
                )}
              >
                {isDone && !failedCheck ? <Check className="h-3 w-3" aria-hidden="true" /> : null}
                <span>{STEP_LABELS[key]}</span>
              </button>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
