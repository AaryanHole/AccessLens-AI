import { ArrowRight, ChevronDown, ExternalLink } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import type { Impact, Issue } from "@/api/types";
import { Badge, EmptyState, Select } from "@/components/ui";

import { ElementPreview } from "./ElementPreview";
import { SeverityBadge } from "./SeverityBadge";

const ORDER: Record<Impact, number> = { critical: 0, serious: 1, moderate: 2, minor: 3 };

interface IssueListProps {
  scanId: string;
  issues: Issue[];
}

export function IssueList({ scanId, issues }: IssueListProps) {
  const [impact, setImpact] = useState<Impact | "all">("all");

  const filtered = useMemo(() => {
    const rows = impact === "all" ? issues : issues.filter((issue) => issue.impact === impact);
    return [...rows].sort(
      (a, b) => (ORDER[a.impact] ?? 9) - (ORDER[b.impact] ?? 9) || a.rule_id.localeCompare(b.rule_id),
    );
  }, [impact, issues]);

  const counts = useMemo(() => {
    const result: Record<string, number> = {};
    for (const issue of issues) result[issue.impact] = (result[issue.impact] ?? 0) + 1;
    return result;
  }, [issues]);

  if (issues.length === 0) {
    return (
      <EmptyState
        title="No violations found by the automated ruleset"
        description="The scanned ruleset reported nothing. That does not prove the page is accessible: automated checks cover only part of WCAG 2.1 A/AA."
      />
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-mist-500">
          {issues.length} rule violations · {issues.reduce((sum, issue) => sum + issue.node_count, 0)}{" "}
          affected nodes
        </p>
        <div className="flex items-center gap-2">
          <label htmlFor="impact-filter" className="text-xs text-mist-500">
            Severity
          </label>
          <Select
            id="impact-filter"
            value={impact}
            onChange={(event) => setImpact(event.target.value as Impact | "all")}
            className="h-8 w-36 text-xs"
          >
            <option value="all">All ({issues.length})</option>
            <option value="critical">Critical ({counts.critical ?? 0})</option>
            <option value="serious">Serious ({counts.serious ?? 0})</option>
            <option value="moderate">Moderate ({counts.moderate ?? 0})</option>
            <option value="minor">Minor ({counts.minor ?? 0})</option>
          </Select>
        </div>
      </div>

      {filtered.length === 0 ? (
        <p className="rounded-xl border border-white/[0.06] bg-ink-900/50 px-4 py-6 text-center text-sm text-mist-500">
          No issues at this severity.
        </p>
      ) : (
        <ul className="space-y-2">
          {filtered.map((issue) => (
            <li key={issue.id}>
              <details className="group rounded-2xl border border-white/[0.07] bg-ink-850/70">
                <summary className="flex cursor-pointer list-none flex-wrap items-center gap-3 px-4 py-3">
                  <ChevronDown
                    aria-hidden="true"
                    className="h-4 w-4 shrink-0 text-mist-600 transition group-open:rotate-180"
                  />
                  <SeverityBadge impact={issue.impact} />
                  <span className="min-w-0 flex-1 truncate text-sm font-medium text-mist-100">
                    {issue.title}
                  </span>
                  <code className="hidden font-mono text-[11px] text-mist-500 sm:inline">
                    {issue.rule_id}
                  </code>
                  <Badge tone="muted">
                    {issue.node_count} {issue.node_count === 1 ? "node" : "nodes"}
                  </Badge>
                  <span className="w-14 text-right font-mono text-[11px] text-mist-500">
                    −{issue.health_cost}
                  </span>
                </summary>

                <div className="space-y-3 border-t border-white/[0.06] px-4 py-3">
                  {issue.description ? (
                    <p className="text-sm leading-relaxed text-mist-400">{issue.description}</p>
                  ) : null}

                  <div className="flex flex-wrap items-center gap-2">
                    {issue.principle ? (
                      <Badge tone="neutral">WCAG: {issue.principle}</Badge>
                    ) : null}
                    {issue.wcag_tags
                      .filter((tag) => tag.startsWith("wcag") && tag.length >= 5)
                      .slice(0, 6)
                      .map((tag) => (
                        <Badge key={tag} tone="muted" className="font-mono">
                          {tag}
                        </Badge>
                      ))}
                    {issue.help_url ? (
                      <a
                        href={issue.help_url}
                        target="_blank"
                        rel="noreferrer"
                        className="al-focus inline-flex items-center gap-1 text-xs text-accent-300 underline-offset-2 hover:underline"
                      >
                        Rule documentation
                        <ExternalLink className="h-3 w-3" aria-hidden="true" />
                      </a>
                    ) : null}
                  </div>

                  <div className="grid gap-2 lg:grid-cols-2">
                    {issue.nodes.map((node) => (
                      <ElementPreview key={node.id} scanId={scanId} node={node} />
                    ))}
                  </div>

                  <Link
                    to={`/issues/${issue.id}`}
                    className="al-focus inline-flex items-center gap-1 text-xs font-medium text-accent-300 underline-offset-2 hover:underline"
                  >
                    Understand this issue
                    <ArrowRight className="h-3 w-3" aria-hidden="true" />
                  </Link>
                </div>
              </details>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
