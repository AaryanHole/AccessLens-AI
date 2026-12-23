import { ArrowRight, Search, Wand2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { fetchScans } from "@/api/scans";
import type { Scan } from "@/api/types";
import {
  Badge,
  Button,
  Card,
  ErrorState,
  Input,
  Pagination,
  Skeleton,
} from "@/components/ui";
import { useApiResource } from "@/hooks/useApiResource";
import { formatDateTime } from "@/lib/format";

const PAGE_SIZE = 6;

interface ScanPickerProps {
  selectedScanId: string | null;
  selectedScan: Scan | null;
  onPickScan: (scanId: string) => void;
  /** Incremented by the page's Refresh button to reload the list. */
  refreshToken: number;
}

/**
 * Step 01 of AI Repair Studio: find and pick a completed scan.
 *
 * Every completed scan is reachable through server-side search and paging, so
 * there is no fixed cap on how many scans the selector can show. Search and
 * page live in local state only: the URL keeps `scanId` and `issueId`, so deep
 * links are never rewritten by browsing the list.
 */
export function ScanPicker({
  selectedScanId,
  selectedScan,
  onPickScan,
  refreshToken,
}: ScanPickerProps) {
  const [queryInput, setQueryInput] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);

  const listing = useApiResource(
    (signal) =>
      fetchScans(
        {
          status: "completed",
          q: query,
          limit: PAGE_SIZE,
          offset: (page - 1) * PAGE_SIZE,
        },
        signal,
      ),
    [query, page, refreshToken],
  );

  // A delete in another tab or a new search can leave the page past the total.
  useEffect(() => {
    if (!listing.data) return;
    const totalPages = Math.max(1, Math.ceil(listing.data.total / PAGE_SIZE));
    if (page > totalPages) setPage(totalPages);
  }, [listing.data, page]);

  const items = listing.data?.items ?? [];
  const total = listing.data?.total ?? 0;
  const searching = query.length > 0;
  const firstLoad = listing.loading && !listing.data;

  return (
    <Card
      title={
        <span className="flex items-center gap-2">
          <span className="font-mono text-[11px] text-accent-300">01</span>
          Select a scan
        </span>
      }
      description="Every finding comes from a stored Chromium + axe scan."
      actions={
        listing.data ? (
          <Badge tone="muted">
            {total} {searching ? "matching" : "completed"}
          </Badge>
        ) : null
      }
    >
      {listing.error && !listing.data ? (
        <ErrorState
          error={listing.error}
          onRetry={listing.reload}
          title="Scan history unavailable"
        />
      ) : firstLoad ? (
        <div className="space-y-2">
          <Skeleton className="h-10 rounded-xl" />
          <Skeleton className="h-16 rounded-xl" />
          <Skeleton className="h-16 rounded-xl" />
        </div>
      ) : !searching && total === 0 ? (
        <div className="space-y-3 rounded-xl border border-white/[0.06] bg-ink-900/50 px-3 py-3">
          <p className="text-xs leading-relaxed text-mist-400">
            No completed scans yet. A repair always starts from a stored scan, so run one
            first, then return here.
          </p>
          <Link to="/scan" className="al-focus inline-flex h-8 items-center gap-2 rounded-xl bg-accent-400 px-3 text-xs font-semibold text-ink-950 hover:bg-accent-300">
            <Wand2 className="h-3.5 w-3.5" aria-hidden="true" />
            Run a scan
          </Link>
        </div>
      ) : (
        <div className="space-y-2">
          <form
            role="search"
            aria-label="Search completed scans"
            className="flex items-end gap-1.5"
            onSubmit={(event) => {
              event.preventDefault();
              setPage(1);
              setQuery(queryInput.trim());
            }}
          >
            <div className="min-w-0 flex-1 space-y-1.5">
              <label
                htmlFor="repair-scan-search"
                className="block text-xs font-medium text-mist-400"
              >
                Search completed scans
              </label>
              <Input
                id="repair-scan-search"
                type="search"
                value={queryInput}
                onChange={(event) => setQueryInput(event.target.value)}
                placeholder="URL, fixture or page title"
              />
            </div>
            <Button
              type="submit"
              variant="secondary"
              className="h-10"
              aria-label="Search completed scans"
              icon={<Search className="h-3.5 w-3.5" aria-hidden="true" />}
            >
              Search
            </Button>
          </form>

          {searching ? (
            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-mist-500">
              <span aria-live="polite">
                {listing.loading
                  ? "Searching…"
                  : `${total} match${total === 1 ? "" : "es"} for “${query}”`}
              </span>
              <button
                type="button"
                onClick={() => {
                  setQueryInput("");
                  setQuery("");
                  setPage(1);
                }}
                className="al-focus inline-flex items-center gap-1 rounded text-accent-300 underline-offset-2 hover:underline"
              >
                <X className="h-3 w-3" aria-hidden="true" />
                Clear search
              </button>
            </div>
          ) : null}

          {listing.error && listing.data ? (
            <ErrorState
              error={listing.error}
              onRetry={listing.reload}
              title="Scan history unavailable"
            />
          ) : null}

          {items.length === 0 && !listing.loading ? (
            <p className="rounded-xl border border-white/[0.06] bg-ink-900/50 px-3 py-3 text-xs leading-relaxed text-mist-500">
              {searching
                ? `No completed scans match “${query}”. Try a shorter search or clear it.`
                : "No completed scans yet."}
            </p>
          ) : (
            <ul
              aria-label="Completed scans"
              aria-busy={listing.loading}
              className="max-h-80 space-y-1.5 overflow-y-auto pr-1"
            >
              {items.map((item) => {
                const active = item.id === selectedScanId;
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => onPickScan(item.id)}
                      aria-pressed={active}
                      className={`al-focus w-full rounded-xl border px-3 py-2 text-left transition ${
                        active
                          ? "border-accent-400/45 bg-accent-400/[0.07]"
                          : "border-white/[0.06] bg-ink-900/50 hover:border-white/[0.14] hover:bg-white/[0.03]"
                      }`}
                    >
                      <span className="block truncate text-xs font-medium text-mist-200">
                        {item.page_title || item.target_input}
                      </span>
                      <span className="mt-0.5 block truncate font-mono text-[10px] text-mist-600">
                        {item.target_type === "demo"
                          ? `fixture: ${item.target_input}`
                          : item.target_input}
                      </span>
                      <span className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-mist-500">
                        <span>{item.score === null ? "No score" : `Score ${item.score}`}</span>
                        <span aria-hidden="true">·</span>
                        <span>
                          {item.counts.total} issue{item.counts.total === 1 ? "" : "s"}
                        </span>
                        <span aria-hidden="true">·</span>
                        <span>{formatDateTime(item.created_at)}</span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}

          {listing.data ? (
            <Pagination
              page={page}
              pageSize={PAGE_SIZE}
              total={listing.data.total}
              itemCount={items.length}
              onPageChange={setPage}
              label="Completed scans pagination"
              itemName="completed scan"
              className="-mx-1 border-t-0 px-1 pb-0 pt-2"
            />
          ) : null}

          {selectedScan ? (
            <div className="space-y-2 rounded-xl border border-white/[0.06] bg-ink-900/50 px-3 py-2.5">
              <p className="truncate text-xs font-medium text-mist-200">
                {selectedScan.page_title || selectedScan.target_input}
              </p>
              <p className="truncate font-mono text-[10px] text-mist-600">
                {selectedScan.target_type === "demo"
                  ? `fixture: ${selectedScan.target_input}`
                  : selectedScan.target_input}
              </p>
              <div className="flex flex-wrap gap-1.5">
                <Badge tone="muted">
                  {selectedScan.score === null ? "No score" : `Score ${selectedScan.score}`}
                </Badge>
                <Badge tone="muted">{selectedScan.counts.total} issues</Badge>
                <Badge tone="muted">axe {selectedScan.axe_version ?? "unknown"}</Badge>
                <Badge tone="muted">{selectedScan.wcag_level}</Badge>
                <Badge tone="muted">
                  {selectedScan.viewport.width}×{selectedScan.viewport.height}
                </Badge>
              </div>
              <Link
                to={`/scans/${selectedScan.id}`}
                className="al-focus inline-flex items-center gap-1 text-[11px] text-accent-300 underline-offset-2 hover:underline"
              >
                Open scan detail
                <ArrowRight className="h-3 w-3" aria-hidden="true" />
              </Link>
            </div>
          ) : (
            <p className="text-[11px] leading-relaxed text-mist-500">
              Pick a scan to list its findings.
            </p>
          )}
        </div>
      )}
    </Card>
  );
}
