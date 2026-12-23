import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import type { ScanStatus } from "@/api/types";

const VALID_STATUSES: readonly string[] = [
  "completed",
  "running",
  "queued",
  "failed",
  "cancelled",
];

export function parseScanStatus(value: string | null): ScanStatus | "" {
  return value && VALID_STATUSES.includes(value) ? (value as ScanStatus) : "";
}

export function parsePageNumber(value: string | null): number {
  if (!value || !/^\d+$/.test(value)) return 1;
  const page = Number(value);
  return Number.isSafeInteger(page) && page >= 1 ? page : 1;
}

interface UpdateOptions {
  replace?: boolean;
}

export interface ScanListQuery {
  /** Search text applied to the API (trimmed). */
  q: string;
  status: ScanStatus | "";
  /** Current page, 1-based. */
  page: number;
  /** Value of the search text box, which can differ from `q` until submitted. */
  qInput: string;
  setQInput: (value: string) => void;
  applySearch: () => void;
  setStatus: (value: ScanStatus | "") => void;
  setPage: (page: number, options?: UpdateOptions) => void;
}

/**
 * List state for Scan History and Reports, kept in the URL query string:
 * `?q=<search>&status=<status>&page=<n>`. Defaults are omitted, so the plain
 * path stays clean. Updates push a history entry, which makes browser Back
 * and Forward move between searches, filters and pages; a reload restores the
 * same view from the URL.
 */
export function useScanListQuery(): ScanListQuery {
  const [searchParams, setSearchParams] = useSearchParams();
  const rawQ = searchParams.get("q");
  const rawStatus = searchParams.get("status");
  const rawPage = searchParams.get("page");
  const q = (rawQ ?? "").trim();
  const status = parseScanStatus(rawStatus);
  const page = parsePageNumber(rawPage);
  const [qInput, setQInput] = useState(q);

  // Keep the text box in sync with the URL (Back/Forward, deep links, Reset).
  useEffect(() => {
    setQInput(q);
  }, [q]);

  // Drop malformed values so the URL always describes the list on screen.
  useEffect(() => {
    const pageInvalid = rawPage !== null && rawPage !== "1" && String(page) !== rawPage;
    const statusInvalid = rawStatus !== null && rawStatus !== "" && status === "";
    if (!pageInvalid && !statusInvalid) return;
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (pageInvalid) {
          if (page > 1) next.set("page", String(page));
          else next.delete("page");
        }
        if (statusInvalid) next.delete("status");
        return next;
      },
      { replace: true },
    );
  }, [rawPage, rawStatus, page, status, setSearchParams]);

  const update = useCallback(
    (
      changes: { q?: string; status?: ScanStatus | ""; page?: number },
      options?: UpdateOptions,
    ) => {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (changes.q !== undefined) {
            if (changes.q) next.set("q", changes.q);
            else next.delete("q");
          }
          if (changes.status !== undefined) {
            if (changes.status) next.set("status", changes.status);
            else next.delete("status");
          }
          if (changes.page !== undefined) {
            if (changes.page > 1) next.set("page", String(changes.page));
            else next.delete("page");
          }
          return next;
        },
        { replace: options?.replace ?? false },
      );
    },
    [setSearchParams],
  );

  const applySearch = useCallback(() => update({ q: qInput.trim(), page: 1 }), [update, qInput]);

  const setStatus = useCallback(
    (value: ScanStatus | "") => update({ status: value, page: 1 }),
    [update],
  );

  const setPage = useCallback(
    (value: number, options?: UpdateOptions) => {
      const safe = Number.isFinite(value) ? Math.max(1, Math.trunc(value)) : 1;
      update({ page: safe }, options);
    },
    [update],
  );

  return { q, status, page, qInput, setQInput, applySearch, setStatus, setPage };
}
