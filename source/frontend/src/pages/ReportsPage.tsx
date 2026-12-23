import {
  CheckCircle2,
  Download,
  FileJson,
  FileText,
  History,
  Printer,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError } from "@/api/client";
import { reportFilename, reportUrl } from "@/api/reports";
import { deleteScan, fetchScans } from "@/api/scans";
import type { ScanListItem, ScanStatus } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { ScanStatusBadge } from "@/components/scan/ScanStatusBadge";
import {
  Badge,
  Button,
  buttonClass,
  Card,
  ConfirmDialog,
  EmptyState,
  ErrorState,
  Input,
  Pagination,
  Select,
  Skeleton,
} from "@/components/ui";
import { useApiResource } from "@/hooks/useApiResource";
import { useScanListQuery } from "@/hooks/useScanListQuery";
import { formatDateTime, formatDuration } from "@/lib/format";

const PAGE_SIZE = 20;

const STATUSES: { value: ScanStatus | ""; label: string }[] = [
  { value: "", label: "All statuses" },
  { value: "completed", label: "Completed" },
  { value: "running", label: "Running" },
  { value: "queued", label: "Queued" },
  { value: "failed", label: "Failed" },
  { value: "cancelled", label: "Cancelled" },
];

export function ReportsPage() {
  const noticeRef = useRef<HTMLDivElement>(null);
  const { q, status, page, qInput, setQInput, applySearch, setStatus, setPage } =
    useScanListQuery();
  const [actionError, setActionError] = useState<ApiError | null>(null);
  const [pendingDelete, setPendingDelete] = useState<ScanListItem | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Tag each response with the query that produced it, so a slow answer for a
  // previous search or page is never mistaken for the current view's total.
  const listing = useApiResource(
    async (signal) => {
      const requested = { q, status, page };
      const result = await fetchScans(
        {
          q,
          status,
          limit: PAGE_SIZE,
          offset: (page - 1) * PAGE_SIZE,
        },
        signal,
      );
      return { ...result, requested };
    },
    [q, status, page],
  );

  // Keep the page inside the real total after a delete, a new filter or a
  // hand-edited URL. Replace so Back never returns to an empty page, and only
  // trust a response that belongs to the query currently shown.
  const requested = listing.data?.requested;
  const dataMatchesQuery =
    requested !== undefined &&
    requested.q === q &&
    requested.status === status &&
    requested.page === page;
  useEffect(() => {
    if (!listing.data || !dataMatchesQuery) return;
    const totalPages = Math.max(1, Math.ceil(listing.data.total / PAGE_SIZE));
    if (page > totalPages) setPage(totalPages, { replace: true });
  }, [listing.data, dataMatchesQuery, page, setPage]);

  useEffect(() => {
    if (notice) noticeRef.current?.focus();
  }, [notice]);

  const pendingLabel = pendingDelete
    ? pendingDelete.page_title || pendingDelete.target_input
    : "";

  const openDelete = (scan: ScanListItem): void => {
    setDeleteError(null);
    setNotice(null);
    setPendingDelete(scan);
  };

  const closeDelete = (): void => {
    if (deleting) return;
    setPendingDelete(null);
    setDeleteError(null);
  };

  const onDeleteConfirm = async (): Promise<void> => {
    if (!pendingDelete || deleting) return;
    const target = pendingDelete;
    const label = target.page_title || target.target_input;

    setDeleting(true);
    setDeleteError(null);
    setActionError(null);
    try {
      await deleteScan(target.id);
      setPendingDelete(null);
      setNotice(`Deleted the scan of “${label}” and its captured evidence.`);
      if (listing.data && listing.data.items.length === 1 && page > 1) {
        setPage(page - 1, { replace: true });
      } else {
        listing.reload();
      }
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

  return (
    <div className="mx-auto max-w-6xl space-y-6 animate-rise">
      <PageHeader
        eyebrow="OUTPUT"
        title="Reports"
        description="Exports are assembled from the stored scan, issues, evidence, explanations, repairs and verifications. Nothing is rescanned or invented at export time."
        actions={
          <Button
            variant="secondary"
            onClick={listing.reload}
            disabled={listing.loading}
            icon={
              <RefreshCw
                className={listing.loading ? "h-4 w-4 animate-spin" : "h-4 w-4"}
                aria-hidden="true"
              />
            }
          >
            Refresh
          </Button>
        }
      />

      <Card>
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            applySearch();
          }}
        >
          <div className="min-w-48 flex-1 space-y-1.5">
            <label htmlFor="reports-q" className="block text-xs font-medium text-mist-400">
              Search by URL, fixture slug or page title
            </label>
            <Input
              id="reports-q"
              type="search"
              value={qInput}
              onChange={(event) => setQInput(event.target.value)}
              placeholder="example.com"
            />
          </div>
          <div className="w-44 space-y-1.5">
            <label htmlFor="reports-status" className="block text-xs font-medium text-mist-400">
              Status
            </label>
            <Select
              id="reports-status"
              value={status}
              onChange={(event) => setStatus(event.target.value as ScanStatus | "")}
            >
              {STATUSES.map((option) => (
                <option key={option.value || "all"} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </div>
          <Button type="submit" variant="primary">
            Apply
          </Button>
        </form>
      </Card>

      {notice ? (
        <div
          ref={noticeRef}
          role="status"
          tabIndex={-1}
          className="flex items-start gap-2 rounded-2xl border border-accent-400/25 bg-accent-400/[0.06] px-4 py-3 text-sm text-accent-200"
        >
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-accent-300" aria-hidden="true" />
          <p>{notice}</p>
        </div>
      ) : null}

      {actionError ? <ErrorState error={actionError} title="The action failed" /> : null}
      {listing.error ? <ErrorState error={listing.error} onRetry={listing.reload} /> : null}

      <div aria-busy={listing.loading}>
        {listing.loading && !listing.data ? (
          <div className="space-y-2">
            <Skeleton className="h-16 rounded-2xl" />
            <Skeleton className="h-16 rounded-2xl" />
            <Skeleton className="h-16 rounded-2xl" />
          </div>
        ) : listing.data && listing.data.items.length === 0 && dataMatchesQuery ? (
          <EmptyState
            icon={<History className="h-5 w-5" aria-hidden="true" />}
            title="No scans to export"
            description="Run a scan or launch a teaching demo, then its report can be exported here."
            action={
              <Link to="/simulator" className={buttonClass("primary")}>
                <FileText className="h-4 w-4" aria-hidden="true" />
                Open the demos
              </Link>
            }
          />
        ) : listing.data ? (
          <Card bodyClassName="p-0">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <caption className="sr-only">
                  Stored scans with JSON and printable HTML export actions, newest first
                </caption>
                <thead className="border-b border-white/[0.06] text-[11px] uppercase tracking-[0.12em] text-mist-600">
                  <tr>
                    <th scope="col" className="px-4 py-3 font-medium">Target</th>
                    <th scope="col" className="px-4 py-3 font-medium">Status</th>
                    <th scope="col" className="px-4 py-3 text-right font-medium">Score</th>
                    <th scope="col" className="px-4 py-3 text-right font-medium">Issues</th>
                    <th scope="col" className="px-4 py-3 font-medium">Created</th>
                    <th scope="col" className="px-4 py-3 text-right font-medium">Export</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.05]">
                  {listing.data.items.map((scan) => {
                    const label = scan.page_title || scan.target_input;
                    return (
                      <tr key={scan.id} className="align-top transition hover:bg-white/[0.03]">
                        <td className="max-w-xs px-4 py-3">
                          <Link
                            to={`/scans/${scan.id}`}
                            className="al-focus block truncate font-medium text-mist-100 hover:text-accent-200"
                          >
                            {label}
                          </Link>
                          <p className="truncate font-mono text-[11px] text-mist-600">
                            {scan.target_type === "demo"
                              ? `fixture: ${scan.target_input}`
                              : scan.target_input}
                          </p>
                        </td>
                        <td className="px-4 py-3">
                          <ScanStatusBadge status={scan.status} />
                        </td>
                        <td className="px-4 py-3 text-right font-mono tabular-nums text-mist-200">
                          {scan.score === null ? "—" : scan.score}
                        </td>
                        <td className="px-4 py-3 text-right tabular-nums text-mist-300">
                          {scan.counts.total}
                        </td>
                        <td className="px-4 py-3 text-xs text-mist-500">
                          {formatDateTime(scan.created_at)}
                          <span className="mt-0.5 block font-mono text-[11px] text-mist-600">
                            {formatDuration(scan.duration_ms)}
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex flex-wrap items-center justify-end gap-1.5">
                            <a
                              href={reportUrl(scan.id, "json")}
                              download={reportFilename(scan.id, "json")}
                              aria-label={`Download the JSON report for ${label}`}
                              className={buttonClass("secondary", "sm")}
                            >
                              <FileJson className="h-3.5 w-3.5" aria-hidden="true" />
                              JSON
                            </a>
                            <a
                              href={reportUrl(scan.id, "html")}
                              target="_blank"
                              rel="noreferrer"
                              aria-label={`Open the printable HTML report for ${label}`}
                              className={buttonClass("secondary", "sm")}
                            >
                              <Printer className="h-3.5 w-3.5" aria-hidden="true" />
                              HTML
                            </a>
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => openDelete(scan)}
                              aria-label={`Delete the scan of ${label}`}
                              icon={<Trash2 className="h-3.5 w-3.5" aria-hidden="true" />}
                            >
                              Delete
                            </Button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <Pagination
              page={page}
              pageSize={PAGE_SIZE}
              total={listing.data.total}
              itemCount={listing.data.items.length}
              onPageChange={setPage}
              label="Reports pagination"
              itemName="scan"
            />
            <p className="border-t border-white/[0.06] px-4 py-2 text-[11px] text-mist-600">
              Deleting a scan also removes its evidence directory.
            </p>
          </Card>
        ) : null}
      </div>

      <Card
        title={
          <span className="flex items-center gap-2">
            <Download className="h-4 w-4 text-accent-400" aria-hidden="true" />
            What the exports contain
          </span>
        }
        description="Both formats are built from the same stored rows, so they cannot disagree with the app."
      >
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <h3 className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-500">
              JSON
            </h3>
            <ul className="mt-2 space-y-1.5 text-sm text-mist-400">
              <li>Scan metadata, score, severity counts and viewport</li>
              <li>Every issue, node selector, failure summary and evidence filename</li>
              <li>Stored explanations, repairs and every verification outcome</li>
            </ul>
          </div>
          <div>
            <h3 className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-500">
              Printable HTML
            </h3>
            <ul className="mt-2 space-y-1.5 text-sm text-mist-400">
              <li>One self-contained page with screenshots embedded as data URIs</li>
              <li>Print rules for A4, so browser → PDF needs no server pipeline</li>
              <li>The automated-coverage and Health Score disclaimers on every page</li>
            </ul>
          </div>
        </div>
        <p className="mt-4 flex flex-wrap items-center gap-2 text-[11px] text-mist-600">
          <Badge tone="muted">axe-core 4.14.1</Badge>
          A repair pass describes a sandboxed reconstruction of the captured page, never the
          live site.
        </p>
      </Card>

      <ConfirmDialog
        open={pendingDelete !== null}
        title="Delete this scan?"
        description={
          <>
            <strong className="font-medium text-mist-200">“{pendingLabel}”</strong> and its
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
