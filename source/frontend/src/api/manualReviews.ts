import { api } from "./client";
import type { ManualReview, ManualReviewList, ManualReviewStatus } from "./types";

export interface ManualReviewUpdatePayload {
  review_notes?: string | null;
  reviewer_id?: string | null;
  resolution?: string | null;
  closed_reason?: string | null;
}

export function fetchManualReviewsForIssue(
  issueId: string,
  page = 1,
  pageSize = 20,
  signal?: AbortSignal,
): Promise<ManualReviewList> {
  return api.get<ManualReviewList>(
    `/issues/${encodeURIComponent(issueId)}/manual-reviews?page=${page}&page_size=${pageSize}`,
    signal,
  );
}

export function fetchManualReviewsForScan(
  scanId: string,
  page = 1,
  pageSize = 20,
  signal?: AbortSignal,
): Promise<ManualReviewList> {
  return api.get<ManualReviewList>(
    `/scans/${encodeURIComponent(scanId)}/manual-reviews?page=${page}&page_size=${pageSize}`,
    signal,
  );
}

export function fetchAllManualReviews(
  status?: ManualReviewStatus | "open" | "",
  page = 1,
  pageSize = 20,
  signal?: AbortSignal,
): Promise<ManualReviewList> {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  if (status) params.set("status", status);
  return api.get<ManualReviewList>(`/manual-reviews?${params.toString()}`, signal);
}

export function fetchPendingManualReviewsCount(signal?: AbortSignal): Promise<number> {
  return api.get<number>("/manual-reviews/pending-count", signal);
}

export function fetchManualReview(reviewId: string, signal?: AbortSignal): Promise<ManualReview> {
  return api.get<ManualReview>(`/manual-reviews/${encodeURIComponent(reviewId)}`, signal);
}

export function updateManualReview(
  reviewId: string,
  payload: ManualReviewUpdatePayload,
): Promise<ManualReview> {
  return api.patch<ManualReview>(`/manual-reviews/${encodeURIComponent(reviewId)}`, payload);
}

export function transitionManualReviewStatus(
  reviewId: string,
  newStatus: ManualReviewStatus,
  options: { note?: string; actorId?: string; closedReason?: string } = {},
): Promise<ManualReview> {
  const params = new URLSearchParams({ new_status: newStatus });
  if (options.note) params.set("note", options.note);
  if (options.actorId) params.set("actor_id", options.actorId);
  if (options.closedReason) params.set("closed_reason", options.closedReason);
  return api.post<ManualReview>(
    `/manual-reviews/${encodeURIComponent(reviewId)}/status?${params.toString()}`,
  );
}
