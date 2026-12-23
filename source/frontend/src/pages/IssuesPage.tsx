import { AlertTriangle, ArrowRight, ClipboardCheck, Search, Wand2 } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { fetchAllIssues } from "@/api/issues";
import type { Impact, VerificationStatus } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { SeverityBadge } from "@/components/scan/SeverityBadge";
import {
  Badge,
  buttonClass,
  Card,
  EmptyState,
  ErrorState,
  Input,
  Pagination,
  Skeleton,
  type BadgeTone,
} from "@/components/ui";
import { useApiResource } from "@/hooks/useApiResource";
import { formatDay } from "@/lib/format";

const PAGE_SIZE = 25;
const SEVERITY_OPTIONS: Array<{ value: Impact | ""; label: string }> = [
  { value: "", label: "All severities" },
  { value: "critical", label: "Critical" },
  { value: "serious", label: "Serious" },
  { value: "moderate", label: "Moderate" },
  { value: "minor", label: "Minor" },
];

const VERIF_BADGE: Record<VerificationStatus, { label: string; tone: BadgeTone }> = {
  pass: { label: "Verified pass", tone: "ok" },
  partial: { label: "Partial", tone: "warn" },
  fail: { label: "Failed", tone: "danger" },
  error: { label: "Not verified", tone: "neutral" },
};

export function IssuesPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialImpact = (searchParams.get("impact") as Impact | "") || "";
  const initialRule = searchParams.get("rule") || "";

  const [query, setQuery] = useState("");
  const [impact, setImpact] = useState<Impact | "">(initialImpact);
  const [ruleId, setRuleId] = useState(initialRule);
  const [offset, setOffset] = useState(0);

  const resource = useApiResource(
    (signal) =>
      fetchAllIssues(
        {
          q: query.trim() || undefined,
          impact: impact || undefined,
          ruleId: ruleId.trim() || undefined,
          limit: PAGE_SIZE,
          offset,
        },
        signal,
      ),
    [query, impact, ruleId, offset],
  );

  const items = resource.data?.items ?? [];
  const total = resource.data?.total ?? 0;

  const updateImpact = (next: Impact | "") => {
    setImpact(next);
    setOffset(0);
    const params = new URLSearchParams(searchParams);
    if (next) params.set("impact", next);
    else params.delete("impact");
    setSearchParams(params, { replace: true });
  };

  return (
    <div className="mx-auto max-w-7xl space-y-6 animate-rise">
      <PageHeader
        eyebrow="Overview"
        title="Issues"
        description="Accessibility findings across all stored scans. Open any finding directly in AI Repair Studio to inspect evidence, preview a patch, or review verification results."
        actions={
          <Link to="/repair" className={buttonClass("secondary")}>
            <Wand2 className="h-4 w-4" aria-hidden="true" />
            AI Repair Studio
          </Link>
        }
      />

      <Card bodyClassName="space-y-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative min-w-[220px] flex-1">
            <Search
              aria-hidden="true"
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-mist-500"
            />
            <Input
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setOffset(0);
              }}
              placeholder="Search rule, title, or target site…"
              aria-label="Search issues"
              className="pl-9"
            />
          </div>
          <label className="flex items-center gap-2 text-xs text-mist-400">
            <span className="sr-only">Filter by rule ID</span>
            <Input
              value={ruleId}
              onChange={(e) => {
                setRuleId(e.target.value);
                setOffset(0);
              }}
              placeholder="Rule ID (e.g. link-name)"
              aria-label="Filter by rule ID"
              className="w-48"
            />
          </label>
          <div role="group" aria-label="Filter by severity" className="flex flex-wrap gap-1.5">
            {SEVERITY_OPTIONS.map((opt) => {
              const active = impact === opt.value;
              return (
                <button
                  key={opt.value || "all"}
                  type="button"
                  aria-pressed={active}
                  onClick={() => updateImpact(opt.value)}
                  className={`al-focus rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                    active
                      ? "border-accent-400/40 bg-accent-400/10 text-accent-200"
                      : "border-white/[0.08] bg-white/[0.02] text-mist-400 hover:border-white/20 hover:text-mist-100"
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>

        {resource.loading && items.length === 0 ? (
          <div className="space-y-2">
            {Array.from({ length: 6 }, (_, i) => (
              <Skeleton key={i} className="h-14 rounded-lg" />
            ))}
          </div>
        ) : resource.error ? (
          <ErrorState error={resource.error} title="Issues unavailable" onRetry={resource.reload} />
        ) : items.length === 0 ? (
          <EmptyState
            icon={<AlertTriangle className="h-5 w-5" aria-hidden="true" />}
            title="No matching issues"
            description="Adjust your search or severity filter, or run a new scan to discover findings."
            action={
              <Link to="/scan" className={buttonClass("primary")}>
                Start a scan
              </Link>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-white/[0.07] text-[11px] font-medium uppercase tracking-[0.08em] text-mist-500">
                  <th className="py-2.5 pr-3">Finding</th>
                  <th className="py-2.5 pr-3">Severity</th>
                  <th className="py-2.5 pr-3">Target</th>
                  <th className="py-2.5 pr-3 text-right">Nodes</th>
                  <th className="py-2.5 pr-3">Status</th>
                  <th className="py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.05]">
                {items.map((issue) => {
                  const verif = issue.latest_verification_status
                    ? VERIF_BADGE[issue.latest_verification_status]
                    : null;
                  return (
                    <tr key={issue.id} className="transition hover:bg-white/[0.02]">
                      <td className="py-3 pr-3">
                        <Link
                          to={`/issues/${issue.id}`}
                          className="al-focus block rounded font-medium text-mist-100 hover:text-accent-200"
                        >
                          {issue.title}
                        </Link>
                        <p className="mt-0.5 font-mono text-[11px] text-mist-500">
                          {issue.rule_id}
                          {issue.principle ? ` · ${issue.principle}` : ""}
                        </p>
                      </td>
                      <td className="py-3 pr-3">
                        <SeverityBadge impact={issue.impact} />
                      </td>
                      <td className="py-3 pr-3">
                        <Link
                          to={`/scans/${issue.scan_id}`}
                          className="al-focus block max-w-[220px] truncate rounded text-mist-300 hover:text-mist-50"
                        >
                          {issue.scan_title || issue.scan_target}
                        </Link>
                        <p className="text-[11px] text-mist-600">
                          {formatDay(issue.scan_created_at.slice(0, 10))}
                        </p>
                      </td>
                      <td className="py-3 pr-3 text-right font-mono tabular-nums text-mist-300">
                        {issue.node_count}
                      </td>
                      <td className="py-3 pr-3">
                        <div className="flex flex-wrap gap-1.5">
                          {verif ? <Badge tone={verif.tone}>{verif.label}</Badge> : null}
                          {issue.open_manual_reviews > 0 ? (
                            <Badge tone="warn">
                              <ClipboardCheck className="mr-1 inline h-3 w-3" aria-hidden="true" />
                              Review ({issue.open_manual_reviews})
                            </Badge>
                          ) : null}
                          {!verif && issue.open_manual_reviews === 0 ? (
                            <Badge tone="muted">
                              {issue.repair_count > 0 ? `${issue.repair_count} draft` : "Open"}
                            </Badge>
                          ) : null}
                        </div>
                      </td>
                      <td className="py-3 text-right">
                        <Link
                          to={`/repair?scanId=${encodeURIComponent(issue.scan_id)}&issueId=${encodeURIComponent(issue.id)}`}
                          className={buttonClass("secondary", "sm")}
                        >
                          Repair
                          <ArrowRight className="h-3 w-3" aria-hidden="true" />
                        </Link>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {total > PAGE_SIZE ? (
          <Pagination
            page={Math.floor(offset / PAGE_SIZE) + 1}
            pageSize={PAGE_SIZE}
            total={total}
            itemCount={items.length}
            onPageChange={(nextPage) => setOffset((nextPage - 1) * PAGE_SIZE)}
            itemName="issues"
          />
        ) : null}
      </Card>
    </div>
  );
}
