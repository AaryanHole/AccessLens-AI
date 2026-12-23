import { api } from "./client";
import type {
  Repair,
  RepairMode,
  RepairSandboxPreview,
  Verification,
} from "./types";

/**
 * Generate a validated patch.
 *
 * `languageTag` is the BCP 47 tag the user confirmed as the page's primary
 * language. The server requires it for `html-has-lang` and never guesses it.
 */
export function createRepair(
  issueId: string,
  mode: RepairMode,
  languageTag?: string | null,
): Promise<Repair> {
  const body: { mode: RepairMode; language_tag?: string } = { mode };
  if (languageTag) body.language_tag = languageTag;
  return api.post<Repair>(`/issues/${encodeURIComponent(issueId)}/repairs`, body);
}

export function fetchRepairs(issueId: string, signal?: AbortSignal): Promise<Repair[]> {
  return api.get<Repair[]>(`/issues/${encodeURIComponent(issueId)}/repairs`, signal);
}

/** Apply a stored patch inside the isolated sandbox and return both documents. */
export function previewRepairInSandbox(repairId: string): Promise<RepairSandboxPreview> {
  return api.post<RepairSandboxPreview>(
    `/repairs/${encodeURIComponent(repairId)}/sandbox-preview`,
  );
}

/** Roll back a stored suggestion: it stays in history but is never re-offered. */
export function rejectRepair(repairId: string): Promise<Repair> {
  return api.post<Repair>(`/repairs/${encodeURIComponent(repairId)}/reject`);
}

export function verifyRepair(repairId: string): Promise<Verification> {
  return api.post<Verification>(`/repairs/${encodeURIComponent(repairId)}/verify`);
}

export function fetchVerifications(
  repairId: string,
  signal?: AbortSignal,
): Promise<Verification[]> {
  return api.get<Verification[]>(
    `/repairs/${encodeURIComponent(repairId)}/verifications`,
    signal,
  );
}
