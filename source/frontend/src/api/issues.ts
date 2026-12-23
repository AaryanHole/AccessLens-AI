import { api } from "./client";
import type {
  CrossScanIssue,
  Explanation,
  ExplainProvider,
  Impact,
  IssueDetail,
  Paged,
} from "./types";

export interface ExplainOptions {
  provider?: ExplainProvider;
  force?: boolean;
}

export interface IssueListFilters {
  q?: string;
  impact?: Impact | "";
  principle?: string;
  ruleId?: string;
  scanId?: string;
  limit?: number;
  offset?: number;
}

export function fetchAllIssues(
  filters: IssueListFilters = {},
  signal?: AbortSignal,
): Promise<Paged<CrossScanIssue>> {
  const params = new URLSearchParams();
  if (filters.q) params.set("q", filters.q);
  if (filters.impact) params.set("impact", filters.impact);
  if (filters.principle) params.set("principle", filters.principle);
  if (filters.ruleId) params.set("rule_id", filters.ruleId);
  if (filters.scanId) params.set("scan_id", filters.scanId);
  params.set("limit", String(filters.limit ?? 25));
  params.set("offset", String(filters.offset ?? 0));
  return api.get<Paged<CrossScanIssue>>(`/issues?${params.toString()}`, signal);
}

export function fetchIssue(issueId: string, signal?: AbortSignal): Promise<IssueDetail> {
  return api.get<IssueDetail>(`/issues/${encodeURIComponent(issueId)}`, signal);
}

export function explainIssue(
  issueId: string,
  options: ExplainOptions = {},
): Promise<Explanation> {
  return api.post<Explanation>(`/issues/${encodeURIComponent(issueId)}/explain`, options);
}
