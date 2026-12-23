import {
  AlertTriangle,
  ArrowRight,
  ClipboardCheck,
  FlaskConical,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { ApiError } from "@/api/client";
import type { ActionCenter } from "@/api/types";
import { Badge, buttonClass, Card, EmptyState, ErrorState, Skeleton } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format";

type TabId = "reviews" | "failed" | "unverified" | "critical";

interface ActionCentreCardProps {
  data: ActionCenter | null;
  loading: boolean;
  error: ApiError | null;
  onRetry: () => void;
}

export function ActionCentreCard({ data, loading, error, onRetry }: ActionCentreCardProps) {
  const [tab, setTab] = useState<TabId>("reviews");

  const tabs: Array<{ id: TabId; label: string; count: number }> = [
    { id: "reviews", label: "Reviews", count: data?.open_manual_reviews_count ?? 0 },
    { id: "failed", label: "Failed", count: data?.failed_verifications_count ?? 0 },
    { id: "unverified", label: "Unverified", count: data?.unverified_repairs_count ?? 0 },
    { id: "critical", label: "Critical", count: data?.critical_issues_count ?? 0 },
  ];

  return (
    <Card
      title="Action centre"
      description="Prioritised remediation items from stored database records."
      actions={
        <Link to="/manual-reviews" className={buttonClass("secondary", "sm")}>
          Queue
          <ArrowRight className="h-3 w-3" aria-hidden="true" />
        </Link>
      }
      bodyClassName="p-0"
    >
      <div
        role="tablist"
        aria-label="Action centre queues"
        className="grid grid-cols-4 border-b border-white/[0.06] bg-ink-900/40"
      >
        {tabs.map((item) => {
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setTab(item.id)}
              className={cn(
                "al-focus flex flex-col items-center gap-0.5 border-b-2 px-2 py-2.5 text-center transition",
                active
                  ? "border-accent-400 bg-white/[0.03] text-mist-50"
                  : "border-transparent text-mist-500 hover:text-mist-200",
              )}
            >
              <span className="font-mono text-sm font-semibold tabular-nums">
                {data ? item.count : "—"}
              </span>
              <span className="text-[10px] font-medium uppercase tracking-[0.06em]">
                {item.label}
              </span>
            </button>
          );
        })}
      </div>

      <div className="min-h-[240px]">
        {loading && !data ? (
          <div className="space-y-2 p-4">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-12 rounded-lg" />
            ))}
          </div>
        ) : error ? (
          <div className="p-4">
            <ErrorState error={error} title="Action centre unavailable" onRetry={onRetry} />
          </div>
        ) : !data ? null : tab === "reviews" ? (
          data.pending_manual_reviews.length === 0 ? (
            <div className="p-4">
              <EmptyState
                icon={<ClipboardCheck className="h-5 w-5" aria-hidden="true" />}
                title="No open manual reviews"
                description="Refused or ambiguous findings routed from AI Repair Studio appear here."
              />
            </div>
          ) : (
            <ul className="divide-y divide-white/[0.05]">
              {data.pending_manual_reviews.map((mr) => (
                <li key={mr.id} className="flex items-start justify-between gap-3 px-4 py-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="truncate font-mono text-xs font-medium text-mist-100">
                        {mr.rule_id}
                      </span>
                      <Badge tone="warn">{mr.status.replace("_", " ")}</Badge>
                    </div>
                    <p className="mt-1 line-clamp-1 text-[11px] text-mist-400">
                      <ShieldAlert className="mr-1 inline h-3 w-3 text-moderate-300" aria-hidden="true" />
                      {mr.refusal_reason}
                    </p>
                  </div>
                  <Link
                    to={`/repair?scanId=${encodeURIComponent(mr.scan_id)}&issueId=${encodeURIComponent(mr.issue_id)}#manual-review-panel`}
                    className={buttonClass("secondary", "sm")}
                  >
                    Review
                  </Link>
                </li>
              ))}
            </ul>
          )
        ) : tab === "failed" ? (
          data.failed_verifications.length === 0 ? (
            <div className="p-4">
              <EmptyState
                icon={<ShieldCheck className="h-5 w-5" aria-hidden="true" />}
                title="No failed verifications"
                description="Latest verification attempts that failed or remained partial appear here."
              />
            </div>
          ) : (
            <ul className="divide-y divide-white/[0.05]">
              {data.failed_verifications.map((ver) => (
                <li key={ver.id} className="flex items-start justify-between gap-3 px-4 py-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="truncate font-mono text-xs font-medium text-mist-100">
                        {ver.rule_id}
                      </span>
                      <Badge tone={ver.status === "partial" ? "warn" : "danger"}>{ver.status}</Badge>
                    </div>
                    <p className="mt-1 text-[11px] text-mist-400">
                      {ver.nodes_resolved}/{ver.nodes_total} resolved · {ver.new_violations} new
                      issue{ver.new_violations === 1 ? "" : "s"}
                    </p>
                  </div>
                  <Link
                    to={`/repair?scanId=${encodeURIComponent(ver.scan_id)}&issueId=${encodeURIComponent(ver.issue_id)}#verify`}
                    className={buttonClass("secondary", "sm")}
                  >
                    Inspect
                  </Link>
                </li>
              ))}
            </ul>
          )
        ) : tab === "unverified" ? (
          data.unverified_repairs.length === 0 ? (
            <div className="p-4">
              <EmptyState
                icon={<FlaskConical className="h-5 w-5" aria-hidden="true" />}
                title="No unverified repairs"
                description="Draft repairs awaiting sandbox verification appear here."
              />
            </div>
          ) : (
            <ul className="divide-y divide-white/[0.05]">
              {data.unverified_repairs.map((rep) => (
                <li key={rep.id} className="flex items-start justify-between gap-3 px-4 py-3">
                  <div className="min-w-0">
                    <span className="truncate font-mono text-xs font-medium text-mist-100">
                      {rep.rule_id}
                    </span>
                    <p className="mt-1 text-[11px] text-mist-400">
                      {rep.patch_kind} · {formatDateTime(rep.created_at)}
                    </p>
                  </div>
                  <Link
                    to={`/repair?scanId=${encodeURIComponent(rep.scan_id)}&issueId=${encodeURIComponent(rep.issue_id)}#preview`}
                    className={buttonClass("secondary", "sm")}
                  >
                    Sandbox
                  </Link>
                </li>
              ))}
            </ul>
          )
        ) : data.critical_issues.length === 0 ? (
          <div className="p-4">
            <EmptyState
              icon={<ShieldCheck className="h-5 w-5" aria-hidden="true" />}
              title="No unverified critical findings"
              description="Critical and serious findings without a verified passing patch appear here."
            />
          </div>
        ) : (
          <ul className="divide-y divide-white/[0.05]">
            {data.critical_issues.map((iss) => (
              <li key={iss.id} className="flex items-start justify-between gap-3 px-4 py-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="truncate text-xs font-medium text-mist-100">
                      {iss.title}
                    </span>
                    <Badge tone={iss.impact === "critical" ? "danger" : "warn"}>
                      {iss.impact}
                    </Badge>
                  </div>
                  <p className="mt-1 truncate text-[11px] text-mist-500">
                    <AlertTriangle className="mr-1 inline h-3 w-3 text-mist-600" aria-hidden="true" />
                    {iss.rule_id} · {iss.page_title || iss.target_input}
                  </p>
                </div>
                <Link
                  to={`/repair?scanId=${encodeURIComponent(iss.scan_id)}&issueId=${encodeURIComponent(iss.id)}`}
                  className={buttonClass("secondary", "sm")}
                >
                  Repair
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>

      {data && data.pending_manual_reviews_count !== data.open_manual_reviews_count ? (
        <p className="border-t border-white/[0.06] px-4 py-2 text-[11px] text-mist-500">
          Open reviews ({data.open_manual_reviews_count}) include{" "}
          {data.pending_manual_reviews_count} pending, plus in-progress or awaiting-evidence items.
        </p>
      ) : null}
    </Card>
  );
}
