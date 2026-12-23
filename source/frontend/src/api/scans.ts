import { api } from "./client";
import type {
  Impact,
  Issue,
  Paged,
  Scan,
  ScanCreate,
  ScanEvent,
  ScanListItem,
  ScanStatus,
} from "./types";

export interface ScanListFilters {
  q?: string;
  status?: ScanStatus | "";
  days?: number;
  impact?: Impact | "";
  date?: string;
  limit?: number;
  offset?: number;
}

export function createScan(payload: ScanCreate): Promise<Scan> {
  return api.post<Scan>("/scans", payload);
}

export function fetchScan(scanId: string, signal?: AbortSignal): Promise<Scan> {
  return api.get<Scan>(`/scans/${encodeURIComponent(scanId)}`, signal);
}

export function fetchScans(
  filters: ScanListFilters = {},
  signal?: AbortSignal,
): Promise<Paged<ScanListItem>> {
  const params = new URLSearchParams();
  if (filters.q) params.set("q", filters.q);
  if (filters.status) params.set("status", filters.status);
  if (filters.days !== undefined) params.set("days", String(filters.days));
  if (filters.impact) params.set("impact", filters.impact);
  if (filters.date) params.set("date", filters.date);
  params.set("limit", String(filters.limit ?? 25));
  params.set("offset", String(filters.offset ?? 0));
  return api.get<Paged<ScanListItem>>(`/scans?${params.toString()}`, signal);
}

export function fetchScanIssues(
  scanId: string,
  signal?: AbortSignal,
  limit = 200,
): Promise<Paged<Issue>> {
  return api.get<Paged<Issue>>(
    `/scans/${encodeURIComponent(scanId)}/issues?limit=${limit}`,
    signal,
  );
}

export function fetchScanEvents(scanId: string, signal?: AbortSignal): Promise<ScanEvent[]> {
  return api.get<ScanEvent[]>(`/scans/${encodeURIComponent(scanId)}/events`, signal);
}

export function cancelScan(scanId: string): Promise<Scan> {
  return api.post<Scan>(`/scans/${encodeURIComponent(scanId)}/cancel`);
}

export function deleteScan(scanId: string): Promise<void> {
  return api.delete<void>(`/scans/${encodeURIComponent(scanId)}`);
}

/** Absolute-from-origin URL for a captured evidence file. */
export function evidenceUrl(scanId: string, filename: string): string {
  return `${api.base}/scans/${encodeURIComponent(scanId)}/evidence/${encodeURIComponent(filename)}`;
}

export function isTerminal(status: ScanStatus | undefined): boolean {
  return status === "completed" || status === "failed" || status === "cancelled";
}
