import { api } from "./client";

export type ReportFormat = "json" | "html";

/** Same-origin URL that serves the export built from stored rows. */
export function reportUrl(scanId: string, format: ReportFormat): string {
  return `${api.base}/scans/${encodeURIComponent(scanId)}/report?format=${format}`;
}

export function reportFilename(scanId: string, format: ReportFormat): string {
  return `accesslens-${scanId}.${format}`;
}
