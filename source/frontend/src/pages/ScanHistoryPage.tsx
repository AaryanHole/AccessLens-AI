import { CheckCircle2, History, RefreshCw, ScanSearch, Wand2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { fetchScans } from "@/api/scans";
import type { ScanStatus } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { ScanStatusBadge } from "@/components/scan/ScanStatusBadge";
import {
  Button,
  buttonClass,
  Card,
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

interface LocationNotice {
  notice?: string;
}

export function ScanHistoryPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const resultsRef = useRef<HTMLDivElement>(null);

  const { q, status, page, qInput, setQInput, applySearch, setStatus, setPage } =
    useScanListQuery();
  const previousPage = useRef(page);
  const [notice] = useState<string | null>(() => {
    const state = location.state as LocationNotice | null;
    return state?.notice ?? null;
  });

  // Clear the one-time navigation message from history after reading it.
  useEffect(() => {
    const state = location.state as LocationNotice | null;
    if (state?.notice) {
      navigate(location.pathname + location.search, { replace: true, state: null });
    }
  }, [location.state, location.pathname, location.search, navigate]);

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

  // A deletion elsewhere or a hand-edited URL can leave the page past the real
  // total. Replace (not push) so Back does not return to the empty page. Only
  // the response for the current query may clamp: another query's total (for
  // example after Back to a different page) must not rewrite the URL.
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

  // Moving to another page should start at the top of the results, not at the
  // pagination controls at the bottom of the table. Skip the first render so a
  // refreshed or shared URL opens where the browser left it.
  const changedPage = previousPage.current !== page;
  useEffect(() => {
    if (!changedPage) return;
    previousPage.current = page;
    resultsRef.current?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [changedPage, page]);

  return (
    <div className="mx-auto max-w-5xl space-y-6 animate-rise">
      <PageHeader
        eyebrow="History"
        title="Scan History"
        description="Every scan is stored in SQLite with its score, counts and captured evidence."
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

      {notice ? (
        <div
          role="status"
          className="flex items-start gap-2 rounded-2xl border border-accent-400/25 bg-accent-400/[0.06] px-4 py-3 text-sm text-accent-200"
        >
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-accent-300" aria-hidden="true" />
          <p>{notice}</p>
        </div>
      ) : null}

      <Card>
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            applySearch();
          }}
        >
          <div className="min-w-48 flex-1 space-y-1.5">
            <label htmlFor="history-q" className="block text-xs font-medium text-mist-400">
              Search by URL or page title
            </label>
            <Input
              id="history-q"
              type="search"
              value={qInput}
              onChange={(event) => setQInput(event.target.value)}
              placeholder="example.com"
            />
          </div>
          <div className="w-44 space-y-1.5">
            <label htmlFor="history-status" className="block text-xs font-medium text-mist-400">
              Status
            </label>
            <Select
              id="history-status"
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

      {listing.error ? <ErrorState error={listing.error} onRetry={listing.reload} /> : null}

      <div
        ref={resultsRef}
        id="history-results"
        aria-busy={listing.loading}
        className="scroll-mt-24 space-y-2"
      >
        {listing.loading && !listing.data ? (
          <div className="space-y-2">
            <Skeleton className="h-16 rounded-2xl" />
            <Skeleton className="h-16 rounded-2xl" />
            <Skeleton className="h-16 rounded-2xl" />
          </div>
        ) : listing.data && listing.data.items.length === 0 && dataMatchesQuery ? (
          <EmptyState
            icon={<History className="h-5 w-5" aria-hidden="true" />}
            title="No scans yet"
            description="Run a scan against a URL, or try the bundled fixture, and it will appear here."
            action={
              <Link to="/scan" className={buttonClass("primary")}>
                <ScanSearch className="h-4 w-4" aria-hidden="true" />
                Start a scan
              </Link>
            }
          />
        ) : listing.data ? (
          <Card bodyClassName="p-0">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <caption className="sr-only">Scans, newest first</caption>
                <thead className="border-b border-white/[0.06] text-[11px] uppercase tracking-[0.12em] text-mist-600">
                  <tr>
                    <th scope="col" className="px-4 py-3 font-medium">Target</th>
                    <th scope="col" className="px-4 py-3 font-medium">Status</th>
                    <th scope="col" className="px-4 py-3 text-right font-medium">Score</th>
                    <th scope="col" className="px-4 py-3 text-right font-medium">Issues</th>
                    <th scope="col" className="px-4 py-3 text-right font-medium">Duration</th>
                    <th scope="col" className="px-4 py-3 font-medium">Created</th>
                    <th scope="col" className="px-4 py-3 text-right font-medium">
                      Repair
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.05]">
                  {listing.data.items.map((scan) => (
                    <tr key={scan.id} className="transition hover:bg-white/[0.03]">
                      <td className="max-w-xs px-4 py-3">
                        <Link
                          to={`/scans/${scan.id}`}
                          className="al-focus block truncate font-medium text-mist-100 hover:text-accent-200"
                        >
                          {scan.page_title || scan.target_input}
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
                      <td className="px-4 py-3 text-right font-mono text-xs text-mist-500">
                        {formatDuration(scan.duration_ms)}
                      </td>
                      <td className="px-4 py-3 text-xs text-mist-500">
                        {formatDateTime(scan.created_at)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        {scan.status === "completed" ? (
                          <Link
                            to={`/repair?scanId=${scan.id}`}
                            className="al-focus inline-flex items-center gap-1 text-xs text-accent-300 underline-offset-2 hover:underline"
                          >
                            <Wand2 className="h-3.5 w-3.5" aria-hidden="true" />
                            Open repairs
                            <span className="sr-only">
                              {" "}
                              for {scan.page_title || scan.target_input}
                            </span>
                          </Link>
                        ) : (
                          <span className="text-xs text-mist-600">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              page={page}
              pageSize={PAGE_SIZE}
              total={listing.data.total}
              itemCount={listing.data.items.length}
              onPageChange={setPage}
              label="Scan history pagination"
              itemName="scan"
            />
          </Card>
        ) : null}
      </div>
    </div>
  );
}
