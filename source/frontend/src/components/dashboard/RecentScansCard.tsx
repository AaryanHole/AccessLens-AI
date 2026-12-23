import { ArrowRight, History } from "lucide-react";
import { Link } from "react-router-dom";

import type { ScanListItem } from "@/api/types";
import type { ApiError } from "@/api/client";
import { ScanStatusBadge } from "@/components/scan/ScanStatusBadge";
import { buttonClass, Card, EmptyState, ErrorState, Skeleton } from "@/components/ui";
import { formatDay } from "@/lib/format";

interface RecentScansCardProps {
  scans: ScanListItem[];
  totalInRange: number;
  filterSummary: string;
  onClearFilters: () => void;
  loading: boolean;
  error: ApiError | null;
  onRetry: () => void;
}

function scoreTone(score: number | null): string {
  if (score === null) return "text-mist-600";
  if (score >= 90) return "text-ok-400";
  if (score >= 70) return "text-moderate-300";
  return "text-critical-300";
}

export function RecentScansCard({
  scans,
  totalInRange,
  filterSummary,
  onClearFilters,
  loading,
  error,
  onRetry,
}: RecentScansCardProps) {
  return (
    <Card
      title="Recent scans"
      description="Open any scan to inspect its issues, evidence and Health Score."
      actions={
        <Link to="/scans" className={buttonClass("secondary", "sm")}>
          View all
          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Link>
      }
      bodyClassName="p-0"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.06] px-5 py-2.5 text-[11px]">
        <span className="text-mist-500">{filterSummary}</span>
        <button
          type="button"
          onClick={onClearFilters}
          className="al-focus rounded text-mist-500 underline-offset-2 hover:text-mist-200 hover:underline"
        >
          Reset filters
        </button>
      </div>

      {loading && scans.length === 0 ? (
        <div className="space-y-2 px-5 py-4">
          {Array.from({ length: 4 }, (_, index) => (
            <Skeleton key={index} className="h-14 rounded-xl" />
          ))}
        </div>
      ) : error && scans.length === 0 ? (
        <div className="px-5 py-4">
          <ErrorState error={error} onRetry={onRetry} title="Recent scans unavailable" />
        </div>
      ) : scans.length === 0 ? (
        <div className="p-4">
          <EmptyState
            icon={<History className="h-5 w-5" aria-hidden="true" />}
            title="No scans match these filters"
            description="Clear the filters, or run a scan to add a new result to this list."
            action={
              <div className="flex flex-wrap items-center justify-center gap-2">
                <button type="button" onClick={onClearFilters} className={buttonClass("secondary")}>
                  Clear filters
                </button>
                <Link to="/scan" className={buttonClass("primary")}>
                  Start a scan
                </Link>
              </div>
            }
          />
        </div>
      ) : (
        <>
          <div className="hidden grid-cols-[1fr_5rem_4rem_4rem_1.5rem] items-center gap-4 border-b border-white/[0.05] px-5 py-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-mist-600 sm:grid">
            <span>Website</span>
            <span>Scanned</span>
            <span className="text-right">Score</span>
            <span className="text-right">Issues</span>
            <span />
          </div>
          <ul className="divide-y divide-white/[0.05]">
            {scans.map((scan) => (
              <li key={scan.id}>
                <Link
                  to={`/scans/${scan.id}`}
                  className="al-focus group flex items-center gap-3 px-5 py-3 transition hover:bg-white/[0.03] sm:grid sm:grid-cols-[1fr_5rem_4rem_4rem_1.5rem] sm:gap-4"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <p className="truncate text-sm font-medium text-mist-100 group-hover:text-accent-200">
                        {scan.page_title || scan.target_input}
                      </p>
                      {scan.status !== "completed" ? (
                        <ScanStatusBadge status={scan.status} />
                      ) : null}
                    </div>
                    <p className="truncate font-mono text-[11px] text-mist-600">
                      {scan.target_type === "demo"
                        ? `fixture: ${scan.target_input}`
                        : scan.target_input}
                    </p>
                    <p className="mt-0.5 text-[11px] text-mist-500 sm:hidden">
                      Scanned {formatDay(scan.created_at.slice(0, 10))}
                    </p>
                  </div>
                  <span
                    className="hidden text-[11px] text-mist-500 sm:block"
                    title={scan.created_at}
                  >
                    {formatDay(scan.created_at.slice(0, 10))}
                  </span>
                  <span className="w-10 shrink-0 text-right sm:w-auto">
                    <span
                      className={`text-sm font-semibold tabular-nums ${scoreTone(scan.score)}`}
                    >
                      {scan.score ?? "—"}
                    </span>
                  </span>
                  <span className="w-12 shrink-0 text-right text-sm tabular-nums text-mist-300 sm:w-auto">
                    {scan.counts.total}
                  </span>
                  <ArrowRight
                    aria-hidden="true"
                    className="h-4 w-4 shrink-0 text-mist-600 transition group-hover:translate-x-0.5 group-hover:text-accent-300"
                  />
                </Link>
              </li>
            ))}
          </ul>
          <p className="border-t border-white/[0.06] px-5 py-2.5 text-[11px] text-mist-600">
            Showing {scans.length} of {totalInRange} matching scans. Health Score is an internal
            indicator, not a WCAG rating.
          </p>
        </>
      )}
    </Card>
  );
}
