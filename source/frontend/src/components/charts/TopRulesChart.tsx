import { ChevronDown } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { Impact, TopRule } from "@/api/types";
import { Badge, type BadgeTone } from "@/components/ui";
import { cn } from "@/lib/cn";

const IMPACT_TONE: Record<string, BadgeTone> = {
  critical: "danger",
  serious: "warn",
  moderate: "neutral",
  minor: "muted",
};

const TREND_LABEL: Record<string, string> = {
  up: "More findings than the previous period",
  down: "Fewer findings than the previous period",
  flat: "Same as the previous period",
};

interface TopRulesChartProps {
  rules: TopRule[];
  severityFilter: Impact | null;
  principleFilter?: string | null;
}

/** Rule frequency with an expandable detail row; no extra request is needed. */
export function TopRulesChart({ rules, severityFilter, principleFilter }: TopRulesChartProps) {
  const [openRule, setOpenRule] = useState<string | null>(null);
  const shown = rules.slice(0, 6);

  if (rules.length === 0) {
    const filterLabel = [severityFilter, principleFilter].filter(Boolean).join(" · ");
    return (
      <div className="flex h-48 flex-col items-center justify-center rounded-xl border border-dashed border-white/10 bg-white/[0.015] px-4 text-center">
        <p className="text-sm text-mist-300">
          {filterLabel ? `No rules match ${filterLabel} in this range.` : "No issues in this range."}
        </p>
        <p className="mt-1 text-xs text-mist-500">
          {filterLabel
            ? "Clear the filters to see every rule."
            : "Run a scan to start collecting rule frequency."}
        </p>
      </div>
    );
  }

  const max = Math.max(1, ...shown.map((rule) => rule.count));

  return (
    <div className="space-y-2">
      <ul className="space-y-1">
        {shown.map((rule) => {
          const open = openRule === rule.rule_id;
          return (
            <li key={rule.rule_id}>
              <button
                type="button"
                onClick={() => setOpenRule(open ? null : rule.rule_id)}
                aria-expanded={open}
                className="al-focus w-full rounded-xl px-2 py-2 text-left transition hover:bg-white/[0.04]"
              >
                <span className="flex items-center gap-2">
                  <span className="min-w-0 flex-1 truncate text-xs font-medium text-mist-200">
                    {rule.title || rule.rule_id}
                  </span>
                  {rule.impact ? (
                    <Badge tone={IMPACT_TONE[rule.impact] ?? "muted"}>{rule.impact}</Badge>
                  ) : null}
                  <span className="w-7 text-right font-mono text-xs tabular-nums text-mist-200">
                    {rule.count}
                  </span>
                  <ChevronDown
                    aria-hidden="true"
                    className={cn(
                      "h-3.5 w-3.5 shrink-0 text-mist-600 transition",
                      open && "rotate-180",
                    )}
                  />
                </span>
                <span className="mt-1 flex items-center gap-2">
                  <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/[0.06]">
                    <span
                      aria-hidden="true"
                      className="block h-full rounded-full bg-accent-400/80 transition-[width] duration-500"
                      style={{ width: `${(rule.count / max) * 100}%` }}
                    />
                  </span>
                  <span className="shrink-0 font-mono text-[10px] text-mist-600">
                    {rule.nodes} element{rule.nodes === 1 ? "" : "s"}
                  </span>
                </span>
              </button>

              {open ? (
                <div className="mx-2 mb-2 rounded-xl border border-white/[0.06] bg-ink-900/60 px-3 py-2.5 text-xs">
                  <p className="font-medium text-mist-200">{rule.title || rule.rule_id}</p>
                  <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-[11px]">
                    <div className="flex justify-between gap-2">
                      <dt className="text-mist-500">Rule</dt>
                      <dd className="truncate font-mono text-mist-300">{rule.rule_id}</dd>
                    </div>
                    <div className="flex justify-between gap-2">
                      <dt className="text-mist-500">Principle</dt>
                      <dd className="capitalize text-mist-300">{rule.principle ?? "—"}</dd>
                    </div>
                    <div className="flex justify-between gap-2">
                      <dt className="text-mist-500">Rule findings</dt>
                      <dd className="tabular-nums text-mist-300">{rule.count}</dd>
                    </div>
                    <div className="flex justify-between gap-2">
                      <dt className="text-mist-500">Elements</dt>
                      <dd className="tabular-nums text-mist-300">{rule.nodes}</dd>
                    </div>
                  </dl>
                  <p className="mt-2 text-[11px] leading-relaxed text-mist-500">
                    {rule.trend ? TREND_LABEL[rule.trend] ?? "No previous period to compare." : null}
                  </p>
                  <Link
                    to={`/issues?rule=${encodeURIComponent(rule.rule_id)}`}
                    className="al-focus mt-2 inline-flex text-[11px] font-medium text-accent-300 underline-offset-2 hover:underline"
                  >
                    Inspect matching issues
                  </Link>
                </div>
              ) : null}
            </li>
          );
        })}
      </ul>
      <p className="text-[11px] text-mist-600">
        <span className="text-mist-400">Measured</span> · grouped by axe rule across stored scans.
        Select a rule for details.
      </p>
    </div>
  );
}
