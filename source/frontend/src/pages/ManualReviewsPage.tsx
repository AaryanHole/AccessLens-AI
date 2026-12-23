import { ArrowRight, ClipboardCheck, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { fetchAllManualReviews } from "@/api/manualReviews";
import type { ManualReviewStatus } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { ManualReviewPanel } from "@/components/repair/ManualReviewPanel";
import {
  Badge,
  buttonClass,
  Card,
  EmptyState,
  ErrorState,
  Skeleton,
  type BadgeTone,
} from "@/components/ui";
import { useApiResource } from "@/hooks/useApiResource";
import { formatDateTime } from "@/lib/format";

const STATUS_TABS: Array<{ value: ManualReviewStatus | "open" | ""; label: string }> = [
  { value: "open", label: "Open" },
  { value: "pending", label: "Pending" },
  { value: "in_progress", label: "In progress" },
  { value: "awaiting_evidence", label: "Awaiting evidence" },
  { value: "resolved", label: "Resolved" },
  { value: "closed", label: "Closed" },
  { value: "", label: "All" },
];

const STATUS_META: Record<ManualReviewStatus, { label: string; tone: BadgeTone }> = {
  pending: { label: "Pending", tone: "warn" },
  in_progress: { label: "In progress", tone: "accent" },
  awaiting_evidence: { label: "Awaiting evidence", tone: "warn" },
  resolved: { label: "Resolved", tone: "ok" },
  closed: { label: "Closed", tone: "muted" },
};

export function ManualReviewsPage() {
  const [status, setStatus] = useState<ManualReviewStatus | "open" | "">("open");
  const [page, setPage] = useState(1);
  const [selectedReviewId, setSelectedReviewId] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState(0);

  const list = useApiResource(
    (signal) => fetchAllManualReviews(status, page, 20, signal),
    [status, page, refreshToken],
  );

  const items = list.data?.items ?? [];
  const activeReview =
    items.find((item) => item.id === selectedReviewId) ?? items[0] ?? null;
  const activeIssueId = activeReview?.issue_id ?? null;

  return (
    <div className="mx-auto max-w-7xl space-y-6 animate-rise">
      <PageHeader
        eyebrow="Remediation"
        title="Manual Reviews"
        description="Persistent queue for refused, ambiguous, or safety-gated findings that cannot be repaired automatically without human judgment."
        actions={
          <button
            type="button"
            onClick={() => setRefreshToken((n) => n + 1)}
            className={buttonClass("secondary")}
          >
            Refresh queue
          </button>
        }
      />

      <div
        role="tablist"
        aria-label="Filter manual reviews by status"
        className="flex flex-wrap gap-1.5"
      >
        {STATUS_TABS.map((tab) => {
          const active = status === tab.value;
          return (
            <button
              key={tab.value || "all"}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => {
                setStatus(tab.value);
                setPage(1);
              }}
              className={`al-focus rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                active
                  ? "border-accent-400/40 bg-accent-400/10 text-accent-200"
                  : "border-white/[0.08] bg-white/[0.02] text-mist-400 hover:border-white/20 hover:text-mist-100"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {list.loading && items.length === 0 ? (
        <div className="grid gap-4 lg:grid-cols-[1fr_1.35fr]">
          <Skeleton className="h-80 rounded-2xl" />
          <Skeleton className="h-80 rounded-2xl" />
        </div>
      ) : list.error ? (
        <ErrorState
          error={list.error}
          title="Manual reviews unavailable"
          onRetry={list.reload}
        />
      ) : items.length === 0 ? (
        <EmptyState
          icon={<ClipboardCheck className="h-5 w-5" aria-hidden="true" />}
          title="No manual reviews in this view"
          description="Findings routed to human review from AI Repair Studio appear here with their missing evidence and audit trail."
          action={
            <Link to="/repair" className={buttonClass("primary")}>
              Open AI Repair Studio
            </Link>
          }
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-[1fr_1.35fr]">
          <Card
            title={`Queue (${list.data?.total ?? items.length})`}
            description="Select a review record to inspect evidence, record notes, or transition status."
            bodyClassName="p-0"
          >
            <ul className="divide-y divide-white/[0.06]">
              {items.map((review) => {
                const selected = review.id === activeReview?.id;
                const meta = STATUS_META[review.status];
                return (
                  <li key={review.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedReviewId(review.id)}
                      aria-pressed={selected}
                      className={`al-focus w-full px-4 py-3 text-left transition ${
                        selected ? "bg-accent-400/[0.07]" : "hover:bg-white/[0.03]"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate font-mono text-xs font-medium text-mist-100">
                          {review.rule_id}
                        </span>
                        <Badge tone={meta.tone}>{meta.label}</Badge>
                      </div>
                      <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-mist-400">
                        <ShieldAlert
                          className="mr-1 inline h-3 w-3 text-moderate-300"
                          aria-hidden="true"
                        />
                        {review.refusal_reason}
                      </p>
                      <div className="mt-2 flex items-center justify-between gap-2 text-[11px] text-mist-600">
                        <span className="font-mono">{review.id.slice(0, 8)}</span>
                        <span>{formatDateTime(review.created_at)}</span>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
            {list.data && (list.data.has_more || page > 1) ? (
              <div className="flex items-center justify-between border-t border-white/[0.06] px-4 py-2.5 text-xs">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className={buttonClass("secondary", "sm")}
                >
                  Previous
                </button>
                <span className="text-mist-500">Page {page}</span>
                <button
                  type="button"
                  disabled={!list.data.has_more}
                  onClick={() => setPage((p) => p + 1)}
                  className={buttonClass("secondary", "sm")}
                >
                  Next
                </button>
              </div>
            ) : null}
          </Card>

          <div className="space-y-3">
            {activeIssueId ? (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs text-mist-500">
                    Issue <code className="font-mono text-mist-300">{activeIssueId}</code>
                  </span>
                  {activeReview ? (
                    <Link
                      to={`/repair?scanId=${encodeURIComponent(activeReview.scan_id)}&issueId=${encodeURIComponent(activeReview.issue_id)}`}
                      className={buttonClass("secondary", "sm")}
                    >
                      Open in Repair Studio
                      <ArrowRight className="h-3 w-3" aria-hidden="true" />
                    </Link>
                  ) : null}
                </div>
                <ManualReviewPanel
                  issueId={activeIssueId}
                  reviewId={activeReview?.id ?? null}
                  refreshToken={refreshToken}
                />
              </>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}
