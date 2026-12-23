import { api } from "./client";
import type { ActionCenter, AnalyticsOverview, TopRule, TrendPoint } from "./types";

export function fetchAnalyticsOverview(
  days: number,
  signal?: AbortSignal,
): Promise<AnalyticsOverview> {
  return api.get<AnalyticsOverview>(`/analytics/overview?days=${days}`, signal);
}

export function fetchAnalyticsTrends(
  days: number,
  groupBy: "target" | "day" = "target",
  signal?: AbortSignal,
): Promise<TrendPoint[]> {
  return api.get<TrendPoint[]>(
    `/analytics/trends?days=${days}&group_by=${groupBy}`,
    signal,
  );
}

export function fetchAnalyticsRules(
  days: number,
  limit = 10,
  signal?: AbortSignal,
): Promise<TopRule[]> {
  return api.get<TopRule[]>(`/analytics/rules?days=${days}&limit=${limit}`, signal);
}

export function fetchActionCenter(limit = 6, signal?: AbortSignal): Promise<ActionCenter> {
  return api.get<ActionCenter>(`/analytics/action-center?limit=${limit}`, signal);
}