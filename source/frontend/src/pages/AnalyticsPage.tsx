import { useState } from "react";
import { Link } from "react-router-dom";

import {
  fetchAnalyticsOverview,
  fetchAnalyticsRules,
  fetchAnalyticsTrends,
} from "@/api/analytics";
import type { Impact, SeverityCounts } from "@/api/types";
import { CategoryDonut } from "@/components/charts/CategoryDonut";
import { ResolutionBar } from "@/components/charts/ResolutionBar";
import { ScoreTrendChart } from "@/components/charts/ScoreTrendChart";
import { SeverityBarChart } from "@/components/charts/SeverityBarChart";
import { TopRulesChart } from "@/components/charts/TopRulesChart";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, buttonClass, Card, ErrorState, Skeleton } from "@/components/ui";
import { useApiResource } from "@/hooks/useApiResource";
import { cn } from "@/lib/cn";

const RANGE_OPTIONS = [7, 30, 90] as const;
const EMPTY_COUNTS: SeverityCounts = { critical: 0, serious: 0, moderate: 0, minor: 0 };

export function AnalyticsPage() {
  const [days, setDays] = useState<number>(30);
  const [severity, setSeverity] = useState<Impact | "all">("all");
  const [principle, setPrinciple] = useState<string | null>(null);
  const [selectedDay, setSelectedDay] = useState<string | null>(null);

  const overview = useApiResource((signal) => fetchAnalyticsOverview(days, signal), [days]);
  const trend = useApiResource((signal) => fetchAnalyticsTrends(days, "day", signal), [days]);
  const rules = useApiResource((signal) => fetchAnalyticsRules(days, 20, signal), [days]);

  const counts = overview.data?.issues_by_severity ?? EMPTY_COUNTS;
  const totalIssues = counts.critical + counts.serious + counts.moderate + counts.minor;
  const resolvedIssues = overview.data?.resolved_issues ?? 0;

  const scopedRules = (rules.data ?? [])
    .filter((rule) => severity === "all" || rule.impact === severity)
    .filter((rule) => principle === null || rule.principle === principle);

  return (
    <div className="mx-auto max-w-7xl space-y-6 animate-rise">
      <PageHeader
        eyebrow="Insights"
        title="Analytics"
        description="Historical scan trends, severity distribution, WCAG principle breakdown, and rule frequency measured strictly from stored database rows."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <div
              role="group"
              aria-label="Date range"
              className="inline-flex items-center gap-1 rounded-lg border border-white/[0.08] bg-ink-850/70 p-1"
            >
              {RANGE_OPTIONS.map((value) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={days === value}
                  onClick={() => {
                    setDays(value);
                    setSelectedDay(null);
                  }}
                  className={cn(
                    "al-focus rounded-md px-2.5 py-1 text-xs font-medium transition",
                    days === value
                      ? "bg-white/[0.09] text-mist-50"
                      : "text-mist-400 hover:text-mist-100",
                  )}
                >
                  {value}d
                </button>
              ))}
            </div>
            <Link to="/reports" className={buttonClass("secondary", "sm")}>
              Export reports
            </Link>
          </div>
        }
      />

      {overview.error ? (
        <ErrorState
          error={overview.error}
          title="Analytics unavailable"
          onRetry={() => {
            overview.reload();
            trend.reload();
            rules.reload();
          }}
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-3">
          <Card
            title="Health Score trend"
            description="Average internal Health Score of completed scans per UTC day."
            actions={<Badge tone="muted">Last {days} days</Badge>}
            className="lg:col-span-2"
          >
            {trend.loading && !trend.data ? (
              <Skeleton className="h-60 rounded-xl" />
            ) : trend.error ? (
              <ErrorState error={trend.error} onRetry={trend.reload} title="Trend unavailable" />
            ) : (
              <ScoreTrendChart
                points={trend.data ?? []}
                selectedDay={selectedDay}
                onSelectDay={setSelectedDay}
              />
            )}
          </Card>

          <Card
            title="Severity & verified fixes"
            description="Issue counts by axe impact. Verified excludes partial and failed trials."
          >
            {overview.loading && !overview.data ? (
              <Skeleton className="h-48 rounded-xl" />
            ) : overview.data ? (
              <div className="space-y-4">
                <SeverityBarChart
                  counts={counts}
                  active={severity === "all" ? null : severity}
                  onSelect={(val) => setSeverity(val ?? "all")}
                />
                <div className="border-t border-white/[0.06] pt-4">
                  <ResolutionBar resolved={resolvedIssues} total={totalIssues} />
                </div>
              </div>
            ) : null}
          </Card>

          <Card
            title="Top failing rules"
            description="Grouped by axe rule ID across stored scans."
            actions={
              severity !== "all" || principle !== null ? (
                <button
                  type="button"
                  onClick={() => {
                    setSeverity("all");
                    setPrinciple(null);
                  }}
                  className="al-focus text-xs text-mist-400 hover:text-mist-100 hover:underline"
                >
                  Clear filters
                </button>
              ) : undefined
            }
            className="lg:col-span-2"
          >
            {rules.loading && !rules.data ? (
              <Skeleton className="h-56 rounded-xl" />
            ) : rules.error ? (
              <ErrorState error={rules.error} onRetry={rules.reload} title="Rules unavailable" />
            ) : (
              <TopRulesChart
                rules={scopedRules}
                severityFilter={severity === "all" ? null : severity}
                principleFilter={principle}
              />
            )}
          </Card>

          <Card
            title="WCAG principles"
            description="Filter top rules by POUR principle."
          >
            {overview.loading && !overview.data ? (
              <Skeleton className="h-44 rounded-xl" />
            ) : overview.data ? (
              <CategoryDonut
                items={overview.data.top_principles}
                active={principle}
                onSelect={setPrinciple}
              />
            ) : null}
          </Card>
        </div>
      )}
    </div>
  );
}
