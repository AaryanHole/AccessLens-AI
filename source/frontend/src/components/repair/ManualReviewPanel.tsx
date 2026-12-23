import { ArrowRight, ClipboardCheck, Clock, ShieldAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { toApiError } from "@/api/client";
import {
  fetchManualReview,
  fetchManualReviewsForIssue,
  transitionManualReviewStatus,
  updateManualReview,
} from "@/api/manualReviews";
import type { ManualReview, ManualReviewStatus } from "@/api/types";
import { Badge, Button, Card, Input, Select, type BadgeTone } from "@/components/ui";
import { formatDateTime } from "@/lib/format";

const STATUS_META: Record<
  ManualReviewStatus,
  { label: string; buttonLabel: string; tone: BadgeTone }
> = {
  pending: { label: "Open — awaiting review", buttonLabel: "Open", tone: "warn" },
  in_progress: {
    label: "In progress — reviewer working",
    buttonLabel: "In progress",
    tone: "accent",
  },
  awaiting_evidence: {
    label: "Awaiting evidence",
    buttonLabel: "Awaiting evidence",
    tone: "warn",
  },
  resolved: {
    label: "Resolved — remediation recorded",
    buttonLabel: "Resolved",
    tone: "ok",
  },
  closed: { label: "Closed — review completed", buttonLabel: "Closed", tone: "muted" },
};

const ALLOWED_NEXT: Record<ManualReviewStatus, ManualReviewStatus[]> = {
  pending: ["in_progress", "closed"],
  in_progress: ["awaiting_evidence", "resolved", "closed"],
  awaiting_evidence: ["in_progress", "closed"],
  resolved: ["closed"],
  closed: [],
};

const CATEGORY_META: Record<string, { label: string; tone: BadgeTone }> = {
  insufficient_evidence: { label: "Insufficient evidence", tone: "warn" },
  unsafe_automatic_repair: { label: "Unsafe to automate", tone: "danger" },
  provider_unavailable: { label: "Provider unavailable", tone: "muted" },
  refused: { label: "Refused", tone: "warn" },
};

function categoryMeta(category: string) {
  return (
    CATEGORY_META[category] ?? {
      label: category.replaceAll("_", " "),
      tone: "muted" as BadgeTone,
    }
  );
}

interface ManualReviewPanelProps {
  issueId: string;
  /** When set, this exact review record is shown instead of the first for the issue. */
  reviewId?: string | null;
  refreshToken?: number;
}

export function ManualReviewPanel({ issueId, reviewId = null, refreshToken = 0 }: ManualReviewPanelProps) {
  const [reviews, setReviews] = useState<ManualReview[]>([]);
  const [selected, setSelected] = useState<ManualReview | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [reviewer, setReviewer] = useState("");
  const [notes, setNotes] = useState("");
  const [resolution, setResolution] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    fetchManualReviewsForIssue(issueId, 1, 20, controller.signal)
      .then(async (list) => {
        setReviews(list.items);
        const wanted = reviewId
          ? list.items.find((item) => item.id === reviewId)
          : list.items[0];
        if (wanted) {
          const detail = await fetchManualReview(wanted.id, controller.signal);
          setSelected(detail);
          setReviewer(detail.reviewer_id ?? "");
          setNotes(detail.review_notes ?? "");
          setResolution(detail.resolution ?? "");
        } else {
          setSelected(null);
        }
      })
      .catch((cause) => {
        if (controller.signal.aborted) return;
        setError(toApiError(cause).message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [issueId, reviewId, refreshToken]);

  if (loading && reviews.length === 0) {
    return null;
  }
  if (!selected && !error) {
    return null;
  }

  const onSaveFields = async () => {
    if (!selected || saving) return;
    setSaving(true);
    setError(null);
    setSavedNotice(null);
    try {
      const updated = await updateManualReview(selected.id, {
        reviewer_id: reviewer.trim() || null,
        review_notes: notes.trim() || null,
        resolution: resolution.trim() || null,
      });
      setSelected(updated);
      setReviews((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      setSavedNotice("Notes saved.");
    } catch (cause) {
      setError(toApiError(cause).message);
    } finally {
      setSaving(false);
    }
  };

  const selectReview = async (id: string) => {
    if (saving) return;
    setError(null);
    try {
      const detail = await fetchManualReview(id);
      setSelected(detail);
      setReviewer(detail.reviewer_id ?? "");
      setNotes(detail.review_notes ?? "");
      setResolution(detail.resolution ?? "");
    } catch (cause) {
      setError(toApiError(cause).message);
    }
  };

  const onTransition = async (nextStatus: ManualReviewStatus) => {
    if (!selected || saving) return;
    setSavedNotice(null);
    if (
      (nextStatus === "resolved" || nextStatus === "closed") &&
      !resolution.trim() &&
      !notes.trim()
    ) {
      setError(
        nextStatus === "closed"
          ? "Add a resolution summary or reviewer note before closing this review."
          : "Add a resolution summary or reviewer note before marking this review resolved.",
      );
      return;
    }
    setSaving(true);
    setError(null);
    try {
      if (
        (reviewer.trim() || null) !== (selected.reviewer_id ?? null) ||
        (notes.trim() || null) !== (selected.review_notes ?? null) ||
        (resolution.trim() || null) !== (selected.resolution ?? null)
      ) {
        await updateManualReview(selected.id, {
          reviewer_id: reviewer.trim() || null,
          review_notes: notes.trim() || null,
          resolution: resolution.trim() || null,
        });
      }
      const updated = await transitionManualReviewStatus(selected.id, nextStatus, {
        actorId: reviewer.trim() || undefined,
        note: notes.trim() || resolution.trim() || undefined,
        closedReason: nextStatus === "closed" ? resolution.trim() || notes.trim() || undefined : undefined,
      });
      setSelected(updated);
      setReviews((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      setSavedNotice(`Status updated to ${STATUS_META[nextStatus].label}.`);
    } catch (cause) {
      setError(toApiError(cause).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card
      title="Manual review required"
      description="Persistent human-review workflow for refused or uncertain repairs."
      actions={
        selected ? (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-[11px]">
            <span className="inline-flex items-center gap-1.5 text-mist-400">
              <span>Repair:</span>
              <Badge tone={categoryMeta(selected.category).tone}>
                {categoryMeta(selected.category).label}
              </Badge>
            </span>
            <span aria-hidden="true" className="text-mist-600">
              ·
            </span>
            <span className="inline-flex items-center gap-1.5 text-mist-400">
              <span>Review:</span>
              <Badge tone={STATUS_META[selected.status].tone}>
                {STATUS_META[selected.status].label}
              </Badge>
            </span>
          </div>
        ) : undefined
      }
    >
      {error ? (
        <p role="alert" className="mb-3 rounded-lg border border-critical-500/30 bg-critical-500/10 px-3 py-2 text-xs text-critical-300">
          {error}
        </p>
      ) : null}
      {savedNotice && !error ? (
        <p role="status" className="mb-3 rounded-lg border border-ok-400/25 bg-ok-400/10 px-3 py-2 text-xs text-ok-400">
          {savedNotice}
        </p>
      ) : null}
      {selected && (selected.status === "resolved" || selected.status === "closed") ? (
        <p className="mb-3 rounded-lg border border-white/[0.08] bg-ink-900/50 px-3 py-2 text-xs text-mist-300">
          Review workflow is <strong className="font-medium text-mist-100">{STATUS_META[selected.status].buttonLabel}</strong>. This does{" "}
          <strong className="font-medium text-mist-100">not</strong> automatically mark the underlying accessibility finding as fixed — update the source HTML and re-scan to verify.
        </p>
      ) : null}

      {selected ? (
        <div className="space-y-4">
          {reviews.length > 1 ? (
            <div className="flex flex-wrap items-center gap-2">
              <label htmlFor="manual-review-picker" className="text-[11px] text-mist-500">
                Review record
              </label>
              <Select
                id="manual-review-picker"
                value={selected.id}
                onChange={(event) => void selectReview(event.target.value)}
                className="h-8 w-64 text-xs"
              >
                {reviews.map((review, index) => (
                  <option key={review.id} value={review.id}>
                    {index === 0 ? "Latest" : formatDateTime(review.created_at)} ·{" "}
                    {categoryMeta(review.category).label}
                  </option>
                ))}
              </Select>
            </div>
          ) : null}

          <div className="flex flex-wrap items-center gap-3 text-[11px] text-mist-500">
            <Link
              to={`/issues/${selected.issue_id}`}
              className="al-focus text-accent-300 underline-offset-2 hover:underline"
            >
              Open the finding
            </Link>
            <Link
              to={`/repair?scanId=${encodeURIComponent(selected.scan_id)}&issueId=${encodeURIComponent(selected.issue_id)}`}
              className="al-focus inline-flex items-center gap-1 text-accent-300 underline-offset-2 hover:underline"
            >
              Open in Repair Studio
              <ArrowRight className="h-3 w-3" aria-hidden="true" />
            </Link>
          </div>

          <div className="rounded-xl border border-moderate-500/20 bg-moderate-500/[0.06] p-3 text-xs text-mist-200">
            <p className="flex items-center gap-1.5 font-semibold text-moderate-300">
              <ShieldAlert className="h-4 w-4" aria-hidden="true" />
              Refusal reason
            </p>
            <p className="mt-1 text-mist-300">{selected.refusal_reason}</p>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-mist-500">
                Missing evidence
              </p>
              <ul className="list-disc space-y-1 pl-4 text-xs text-mist-300">
                {selected.missing_evidence.length > 0 ? (
                  selected.missing_evidence.map((item) => <li key={item}>{item}</li>)
                ) : (
                  <li>None recorded</li>
                )}
              </ul>
            </div>
            <div className="space-y-1">
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-mist-500">
                Affected elements
              </p>
              <ul className="space-y-1 font-mono text-[11px] text-mist-300">
                {selected.affected_elements.length > 0 ? (
                  selected.affected_elements.map((el) => <li key={el}>{el}</li>)
                ) : (
                  <li className="font-sans text-mist-500">See issue selector</li>
                )}
              </ul>
            </div>
          </div>

          <div className="space-y-1">
            <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-mist-500">
              Recommended action &amp; verification steps
            </p>
            <p className="text-xs leading-relaxed text-mist-300">{selected.recommended_action}</p>
            {selected.verification_requirements.length > 0 ? (
              <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-mist-400">
                {selected.verification_requirements.map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ul>
            ) : null}
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1 text-xs text-mist-400">
              <span className="block font-medium text-mist-300">Reviewer</span>
              <Input
                value={reviewer}
                onChange={(e) => setReviewer(e.target.value)}
                placeholder="e.g. a11y-reviewer"
              />
            </label>
            <label className="space-y-1 text-xs text-mist-400">
              <span className="block font-medium text-mist-300">Resolution summary</span>
              <Input
                value={resolution}
                onChange={(e) => setResolution(e.target.value)}
                placeholder="Document manual fix applied"
              />
            </label>
          </div>

          <label className="block space-y-1 text-xs text-mist-400">
            <span className="block font-medium text-mist-300">Reviewer notes</span>
            <Input
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Observations, screen reader check, or evidence needed"
            />
          </label>

          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" size="sm" onClick={onSaveFields} disabled={saving}>
              <ClipboardCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Save notes
            </Button>
            {ALLOWED_NEXT[selected.status].map((next) => (
              <Button
                key={next}
                variant={next === "resolved" ? "primary" : "secondary"}
                size="sm"
                onClick={() => onTransition(next)}
                disabled={saving}
              >
                Move to {STATUS_META[next].buttonLabel}
              </Button>
            ))}
          </div>

          {selected.history.length > 0 ? (
            <div className="border-t border-white/[0.06] pt-3">
              <p className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-mist-500">
                <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                Audit history ({selected.history.length})
              </p>
              <ol className="space-y-1.5 text-xs text-mist-400">
                {selected.history.map((entry) => (
                  <li key={entry.id} className="flex flex-wrap items-baseline justify-between gap-2">
                    <span>
                      <span className="font-mono text-[11px] text-mist-300">{entry.action}</span>
                      {entry.actor_id ? ` · ${entry.actor_id}` : ""}
                      {entry.note ? ` — ${entry.note}` : ""}
                    </span>
                    <span className="text-[11px] text-mist-600">{formatDateTime(entry.created_at)}</span>
                  </li>
                ))}
              </ol>
            </div>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}
