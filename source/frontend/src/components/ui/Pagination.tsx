import { ChevronLeft, ChevronRight } from "lucide-react";

import { cn } from "@/lib/cn";

import { Button } from "./Button";

interface PaginationProps {
  /** Current page, 1-based. */
  page: number;
  pageSize: number;
  /** Total number of records reported by the API. */
  total: number;
  /** Number of rows rendered on this page. */
  itemCount: number;
  onPageChange: (page: number) => void;
  label?: string;
  itemName?: string;
  className?: string;
}

type PageEntry = number | "gap";

function pageEntries(current: number, totalPages: number): PageEntry[] {
  if (totalPages <= 7) {
    return Array.from({ length: totalPages }, (_, index) => index + 1);
  }

  const wanted = new Set([1, totalPages, current - 1, current, current + 1]);
  if (current <= 3) {
    wanted.add(2);
    wanted.add(3);
    wanted.add(4);
  }
  if (current >= totalPages - 2) {
    wanted.add(totalPages - 3);
    wanted.add(totalPages - 2);
    wanted.add(totalPages - 1);
  }

  const sorted = [...wanted]
    .filter((value) => value >= 1 && value <= totalPages)
    .sort((a, b) => a - b);

  const entries: PageEntry[] = [];
  sorted.forEach((value, index) => {
    if (index > 0 && value - sorted[index - 1] > 1) entries.push("gap");
    entries.push(value);
  });
  return entries;
}

/**
 * Accessible pagination for API-backed lists.
 *
 * Buttons are real controls with visible text for Previous and Next, page
 * numbers with `aria-current="page"`, and a polite status line with the record
 * count reported by the server.
 */
export function Pagination({
  page,
  pageSize,
  total,
  itemCount,
  onPageChange,
  label = "Pagination",
  itemName = "record",
  className,
}: PaginationProps) {
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const safePage = Math.min(Math.max(1, page), totalPages);
  const start = total === 0 ? 0 : (safePage - 1) * pageSize + 1;
  const end = Math.min(total, (safePage - 1) * pageSize + itemCount);
  const plural = total === 1 ? itemName : `${itemName}s`;

  return (
    <div
      className={cn(
        "flex flex-wrap items-center justify-between gap-3 border-t border-white/[0.06] px-4 py-3",
        className,
      )}
    >
      <p aria-live="polite" className="text-[11px] text-mist-500">
        Showing {start}–{end} of {total} {plural}
        <span className="sr-only"> · Page {safePage} of {totalPages}</span>
      </p>

      <nav aria-label={label} className="flex flex-wrap items-center gap-1">
        <Button
          variant="secondary"
          size="sm"
          onClick={() => onPageChange(safePage - 1)}
          disabled={safePage <= 1}
          aria-label="Previous page"
          icon={<ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />}
        >
          Previous
        </Button>

        {pageEntries(safePage, totalPages).map((entry, index) =>
          entry === "gap" ? (
            <span
              key={`gap-${index}`}
              aria-hidden="true"
              className="px-1 text-xs text-mist-500"
            >
              …
            </span>
          ) : (
            <button
              key={entry}
              type="button"
              onClick={() => onPageChange(entry)}
              aria-label={`Page ${entry}`}
              aria-current={entry === safePage ? "page" : undefined}
              className={cn(
                "al-focus inline-flex h-8 min-w-8 items-center justify-center rounded-xl border px-2 text-xs font-medium transition",
                entry === safePage
                  ? "border-accent-400 bg-accent-400 text-ink-950"
                  : "border-white/10 bg-white/[0.04] text-mist-300 hover:border-accent-400/40 hover:text-mist-50",
              )}
            >
              {entry}
            </button>
          ),
        )}

        <Button
          variant="secondary"
          size="sm"
          onClick={() => onPageChange(safePage + 1)}
          disabled={safePage >= totalPages}
          aria-label="Next page"
          icon={<ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />}
        >
          Next
        </Button>
      </nav>
    </div>
  );
}
