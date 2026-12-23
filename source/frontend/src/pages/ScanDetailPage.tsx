import { ArrowLeft, Ban, RefreshCw, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ApiError } from "@/api/client";
import { cancelScan, deleteScan, evidenceUrl, fetchScanEvents, fetchScanIssues } from "@/api/scans";
import type { Issue, Paged, ScanEvent } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { IssueList } from "@/components/scan/IssueList";
import { ScanProgress } from "@/components/scan/ScanProgress";
import { ScanStatusBadge } from "@/components/scan/ScanStatusBadge";
import { ScoreGauge } from "@/components/scan/ScoreGauge";
import {
  Badge,
  Button,
  buttonClass,
  Card,
  ConfirmDialog,
  ErrorState,
  Skeleton,
} from "@/components/ui";
import { useApiResource } from "@/hooks/useApiResource";
import { useScanPolling } from "@/hooks/useScanPolling";
import { formatDateTime, formatDuration } from "@/lib/format";

const EMPTY_PAGE: Paged<Issue> = { items: [], total: 0, limit: 0, offset: 0 };

export function ScanDetailPage() {
  const { scanId } = useParams<{ scanId: string }>();
  const navigate = useNavigate();
  const { scan, error, isPolling, refresh } = useScanPolling(scanId);
  const [actionError, setActionError] = useState<ApiError | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const active = scan?.status === "queued" || scan?.status === "running";
  // A timed-out or cancelled scan can still hold the findings it recorded first.
  const isPartial = Boolean(
    scan && (scan.status === "failed" || scan.status === "cancelled") && scan.counts.total > 0,
  );

  const events = useApiResource<ScanEvent[]>(
    (signal) => (scanId ? fetchScanEvents(scanId, signal) : Promise.resolve([])),
    [scanId, scan?.stage],
  );

  const issues = useApiResource<Paged<Issue>>(
    (signal) =>
      scanId && scan && (scan.status === "completed" || isPartial)
        ? fetchScanIssues(scanId, signal)
        : Promise.resolve(EMPTY_PAGE),
    [scanId, scan?.status, scan?.counts.total],
  );

  const onCancel = async (): Promise<void> => {
    if (!scanId) return;
    setActionError(null);
    try {
      await cancelScan(scanId);
      refresh();
    } catch (cause) {
      setActionError(cause instanceof ApiError ? cause : null);
    }
  };

  const scanLabel = scan?.page_title || scan?.target_input || "this scan";

  const openDelete = (): void => {
    setActionError(null);
    setDeleteError(null);
    setConfirmOpen(true);
  };

  const closeDelete = (): void => {
    if (deleting) return;
    setConfirmOpen(false);
    setDeleteError(null);
  };

  const onDeleteConfirm = async (): Promise<void> => {
    if (!scanId || deleting) return;
    setDeleting(true);
    setDeleteError(null);
    setActionError(null);
    try {
      await deleteScan(scanId);
      setConfirmOpen(false);
      navigate("/scans", {
        state: {
          notice: `Deleted the scan of “${scanLabel}” and its captured evidence.`,
        },
      });
    } catch (cause) {
      const error =
        cause instanceof ApiError
          ? cause
          : new ApiError("The scan could not be deleted.", "NETWORK_ERROR", 0, null);
      setDeleteError(
        `${error.message}${error.requestId ? ` (request ${error.requestId})` : ""}`,
      );
    } finally {
      setDeleting(false);
    }
  };

  if (!scanId) {
    return <ErrorState error={new ApiError("The scan id is missing.", "NOT_FOUND", 404, null)} />;
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6 animate-rise">
      <div>
        <Link
          to="/scans"
          className="al-focus inline-flex items-center gap-1.5 text-xs text-mist-500 hover:text-mist-200"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          All scans
        </Link>
      </div>

      <PageHeader
        eyebrow={
          scan?.target_type === "demo" ? "Fixture scan" : "Website scan"
        }
        title={scan?.page_title || scan?.target_input || "Scan"}
        description={
          scan ? (
            <span className="font-mono text-xs break-all text-mist-500">
              {scan.target_type === "demo" ? `fixture:${scan.demo_slug}` : scan.target_input}
            </span>
          ) : (
            "Loading scan…"
          )
        }
        actions={
          scan ? (
            <div className="flex flex-wrap items-center gap-2">
              <ScanStatusBadge status={scan.status} />
              {active ? (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => void onCancel()}
                  icon={<Ban className="h-3.5 w-3.5" aria-hidden="true" />}
                >
                  Cancel
                </Button>
              ) : (
                <>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={refresh}
                    icon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}
                  >
                    Refresh
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={openDelete}
                    icon={<Trash2 className="h-3.5 w-3.5" aria-hidden="true" />}
                  >
                    Delete
                  </Button>
                </>
              )}
            </div>
          ) : null
        }
      />

      {error && !scan ? <ErrorState error={error} onRetry={refresh} /> : null}
      {error && scan ? <p className="text-xs text-moderate-300" role="status">{error.message} Retrying on the next poll.</p> : null}
      {actionError ? <ErrorState error={actionError} title="The action failed" /> : null}

      {!scan && !error ? <Skeleton className="h-40 rounded-2xl" /> : null}

      {scan ? (
        <>
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-mist-500">
            <Badge tone="muted">WCAG {scan.wcag_level}</Badge>
            <Badge tone="muted">axe {scan.axe_version ?? "unknown"}</Badge>
            <Badge tone="muted">
              {scan.viewport.width}×{scan.viewport.height}
            </Badge>
            <span>Created {formatDateTime(scan.created_at)}</span>
            <span>· Duration {formatDuration(scan.duration_ms)}</span>
          </div>

          {active ? (
            <ScanProgress scan={scan} events={events.data ?? []} />
          ) : null}

          {scan.status === "failed" && scan.error ? (
            <Card
              title="The scan did not complete"
              description={
                isPartial
                  ? "The scan was stopped before it finished. The findings it had recorded are kept below; they are partial, so no Health Score is reported."
                  : "No results are shown for a failed scan. The events below show how far it got."
              }
              actions={<Badge tone="danger">{scan.error.code}</Badge>}
            >
              <p className="text-sm leading-relaxed text-mist-300">{scan.error.message}</p>
              {events.data && events.data.length > 0 ? (
                <ol className="mt-3 space-y-1 border-t border-white/[0.06] pt-3 font-mono text-[11px] text-mist-500">
                  {events.data.map((event) => (
                    <li key={event.id}>
                      [{event.stage ?? "…"}] {event.message}
                    </li>
                  ))}
                </ol>
              ) : null}
            </Card>
          ) : null}

          {scan.status === "cancelled" ? (
            <Card title="Scan cancelled">
              <p className="text-sm text-mist-400">
                {isPartial
                  ? "The scan was cancelled after it had recorded findings; those partial results are kept below."
                  : "Cancellation was requested before the scan finished, so there are no stored results. Start a new scan to try again."}
              </p>
              {isPartial ? null : (
                <Link to="/scan" className={buttonClass("primary", "md", "mt-4")}>
                  Start a new scan
                </Link>
              )}
            </Card>
          ) : null}

          {isPartial ? (
            <Card
              title="Partial results"
              description="Recorded before the scan stopped. Expand a row to see the evidence captured for each node."
              actions={<Badge tone="muted">{scan.counts.total} issue(s)</Badge>}
            >
              {issues.error ? (
                <ErrorState error={issues.error} onRetry={issues.reload} title="Issues unavailable" />
              ) : issues.loading && !issues.data ? (
                <div className="space-y-2">
                  <Skeleton className="h-12 rounded-xl" />
                  <Skeleton className="h-12 rounded-xl" />
                </div>
              ) : issues.data ? (
                <IssueList scanId={scan.id} issues={issues.data.items} />
              ) : null}
            </Card>
          ) : null}

          {scan.status === "completed" ? (
            <>
              <div className="grid gap-4 lg:grid-cols-[1.1fr_1fr]">
                <Card title="AccessLens Health Score">
                  <ScoreGauge score={scan.score} counts={scan.counts} />
                </Card>

                <Card title="Captured page" description="Full-page screenshot stored with the scan.">
                  <figure>
                    <img
                      src={evidenceUrl(scan.id, "page.png")}
                      alt={`Full-page screenshot of ${scan.page_title || scan.target_input}`}
                      loading="lazy"
                      className="max-h-72 w-full rounded-xl border border-white/[0.06] bg-ink-950 object-contain"
                    />
                    <figcaption className="mt-2 text-[11px] text-mist-600">
                      {scan.final_url ?? scan.target_input}
                      {scan.http_status ? ` · HTTP ${scan.http_status}` : null}
                    </figcaption>
                  </figure>
                </Card>
              </div>

              <Card
                title="Issues"
                description="Grouped by axe rule, with the exact nodes the rule reported. Expand a row to see evidence."
              >
                {issues.error ? (
                  <ErrorState error={issues.error} onRetry={issues.reload} title="Issues unavailable" />
                ) : issues.loading && !issues.data ? (
                  <div className="space-y-2">
                    <Skeleton className="h-12 rounded-xl" />
                    <Skeleton className="h-12 rounded-xl" />
                  </div>
                ) : issues.data ? (
                  <IssueList scanId={scan.id} issues={issues.data.items} />
                ) : null}
              </Card>
            </>
          ) : null}

          {isPolling ? (
            <p className="text-center text-[11px] text-mist-600" role="status">
              Refreshing every 1.2 seconds until the scan finishes.
            </p>
          ) : null}
        </>
      ) : null}

      <ConfirmDialog
        open={confirmOpen}
        title="Delete this scan?"
        description={
          <>
            <strong className="font-medium text-mist-200">“{scanLabel}”</strong> and its
            captured evidence will be removed from SQLite and the evidence folder. This action
            cannot be undone.
          </>
        }
        confirmLabel="Delete scan"
        busyLabel="Deleting…"
        busy={deleting}
        error={deleteError}
        onConfirm={() => void onDeleteConfirm()}
        onCancel={closeDelete}
      />
    </div>
  );
}
