import { api } from "./client";
import type { DemoCatalog, DemoVariant, Scan } from "./types";

export function fetchDemos(signal?: AbortSignal): Promise<DemoCatalog> {
  return api.get<DemoCatalog>("/demos", signal);
}

/** The fixture document, served with its strict preview CSP. */
export function fetchDemoPreview(slug: string, signal?: AbortSignal): Promise<string> {
  return api.text(`/demos/${encodeURIComponent(slug)}/preview`, signal);
}

export function createDemoScan(
  slug: string,
  variant: DemoVariant,
  wcagLevel: "A" | "AA" | "AAA" = "AA",
): Promise<Scan> {
  return api.post<Scan>(`/demos/${encodeURIComponent(slug)}/scan`, {
    variant,
    wcag_level: wcagLevel,
  });
}
