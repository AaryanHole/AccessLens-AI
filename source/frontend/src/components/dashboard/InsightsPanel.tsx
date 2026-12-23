import { Bug, CheckCircle2, Sparkles } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { TopRule } from "@/api/types";

const WEIGHT: Record<string, number> = { critical: 10, serious: 6, moderate: 3, minor: 1 };

const RECOMMENDATIONS: Record<string, string> = {
  "color-contrast":
    "Raise text and background contrast to at least 4.5:1 for body text and 3:1 for large text.",
  label:
    "Give every form field a visible label element with a matching for attribute; use aria-label only when a visible label is impossible.",
  "image-alt":
    "Give each informative image a short, specific alt text, and mark decorative images with an empty alt attribute.",
  "link-name":
    "Give every link text that makes sense out of context, or add an aria-label when the link contains only an icon.",
  "html-has-lang": "Set a valid lang attribute on the html element.",
  "label-content-name-mismatch":
    "Start the accessible name with the text that users can see on the control.",
  "heading-order": "Do not skip heading levels; keep levels in order below one h1.",
  "empty-heading": "Remove empty heading elements, or give them meaningful text.",
  tabindex: "Remove positive tabindex values and keep the document order logical.",
  "document-title": "Give each page a unique, descriptive title element.",
  region: "Wrap page content in landmarks such as main, nav and header.",
  "aria-required-attr": "Add the ARIA attributes that each role requires.",
};

function recommendationFor(rule: TopRule): string {
  return (
    RECOMMENDATIONS[rule.rule_id] ??
    `Review the ${rule.impact ?? "reported"} findings for ${rule.rule_id} in Scan History, then open AI Repair Studio for a validated patch.`
  );
}

function weighted(rule: TopRule): number {
  return (WEIGHT[rule.impact ?? ""] ?? 1) * Math.max(1, rule.count);
}

interface Insight {
  heading: string;
  icon: ReactNode;
  fact: string;
  suggestion?: string;
}

interface InsightsPanelProps {
  rules: TopRule[];
  resolvedIssues: number;
  totalIssues: number;
  days: number;
}

export function InsightsPanel({
  rules,
  resolvedIssues,
  totalIssues,
  days,
}: InsightsPanelProps) {
  const ranked = [...rules].sort((a, b) => weighted(b) - weighted(a));
  const priority = ranked[0] ?? null;
  const widest =
    [...rules]
      .sort((a, b) => b.nodes - a.nodes)
      .find((rule) => rule.rule_id !== priority?.rule_id) ?? null;

  const insights: Insight[] = [];

  if (priority) {
    insights.push({
      heading: "Fix first",
      icon: <Bug className="h-3.5 w-3.5" aria-hidden="true" />,
      fact: `"${priority.title || priority.rule_id}" is the highest-weighted rule: ${priority.count} finding${
        priority.count === 1 ? "" : "s"
      } across ${priority.nodes} element${priority.nodes === 1 ? "" : "s"} with ${
        priority.impact ?? "unknown"
      } impact.`,
      suggestion: recommendationFor(priority),
    });
  }

  if (widest) {
    insights.push({
      heading: "Widest spread",
      icon: <Bug className="h-3.5 w-3.5" aria-hidden="true" />,
      fact: `${widest.rule_id} affects ${widest.nodes} element${
        widest.nodes === 1 ? "" : "s"
      } in this range, the widest reach of any rule.`,
      suggestion: recommendationFor(widest),
    });
  }

  insights.push({
    heading: "Verified progress",
    icon: <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />,
    fact:
      totalIssues === 0
        ? "No findings were recorded in this range."
        : `${resolvedIssues} of ${totalIssues} findings have a sandbox-verified fix in the last ${days} days.`,
    suggestion:
      totalIssues > 0 && resolvedIssues >= totalIssues
        ? "Every finding in this range has a verified patch. Re-scan the site to confirm the fixes in a new capture."
        : "Open AI Repair Studio to generate a patch and test it in the offline sandbox; each run is a real before/after axe trial.",
  });

  if (insights.length === 1) {
    return (
      <div className="space-y-3">
        <p className="rounded-xl border border-white/[0.06] bg-ink-900/50 px-4 py-5 text-sm text-mist-400">
          No findings in this range, so there is nothing to prioritise. Run a scan or widen the
          date range.
        </p>
        <Link
          to="/scan"
          className="al-focus inline-flex items-center gap-1 text-xs font-medium text-accent-300 underline-offset-2 hover:underline"
        >
          <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
          Run a scan
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <ol className="space-y-2.5">
        {insights.map((insight) => (
          <li
            key={insight.heading}
            className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-3.5"
          >
            <div className="flex items-center justify-between gap-2">
              <p className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-mist-500">
                <span className="text-accent-400">{insight.icon}</span>
                {insight.heading}
              </p>
              <span className="rounded-full border border-white/[0.07] px-2 py-0.5 text-[9px] font-medium uppercase tracking-[0.1em] text-mist-600">
                Measured
              </span>
            </div>
            <p className="mt-2 text-sm leading-relaxed text-mist-100">{insight.fact}</p>
            {insight.suggestion ? (
              <p className="mt-2 border-t border-white/[0.05] pt-2 text-[11px] leading-relaxed text-mist-400">
                <span className="font-semibold text-accent-300">Suggested: </span>
                {insight.suggestion}
              </p>
            ) : null}
          </li>
        ))}
      </ol>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link
          to="/repair"
          className="al-focus inline-flex items-center gap-1 text-xs font-medium text-accent-300 underline-offset-2 hover:underline"
        >
          Open AI Repair Studio
        </Link>
        <span className="text-[10px] text-mist-600">Suggestions are rule-based, not measured</span>
      </div>
    </div>
  );
}
