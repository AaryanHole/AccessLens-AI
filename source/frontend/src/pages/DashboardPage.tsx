import {
  AlertTriangle,
  ArrowRight,
  Bug,
  CheckCircle2,
  ClipboardCheck,
  FlaskConical,
  Percent,
  RefreshCw,
  ScanSearch,
  ShieldCheck,
  Wand2,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import {
  fetchActionCenter,
  fetchAnalyticsOverview,
  fetchAnalyticsRules,
  fetchAnalyticsTrends,
} from "@/api/analytics";
import { fetchScans } from "@/api/scans";
import type { Impact, SeverityCounts } from "@/api/types";
import { ResolutionBar } from "@/components/charts/ResolutionBar";
import { ScoreTrendChart } from "@/components/charts/ScoreTrendChart";
import { SeverityBarChart } from "@/components/charts/SeverityBarChart";
import { TopRulesChart } from "@/components/charts/TopRulesChart";
import { ActionCentreCard } from "@/components/dashboard/ActionCentreCard";
import { KpiCard } from "@/components/dashboard/KpiCard";
import { RecentScansCard } from "@/components/dashboard/RecentScansCard";
import { PageHeader } from "@/components/layout/PageHeader";
import {
  Badge,
  Button,
  buttonClass,
  Card,
  EmptyState,
  ErrorState,
  Skeleton,
  StatusDot,
  type StatusTone,
} from "@/components/ui";
import { useApiResource } from "@/hooks/useApiResource";
import { useHealth, useMeta } from "@/hooks/useSystemStatus";
import { cn } from "@/lib/cn";
import { formatClockTime, formatDay } from "@/lib/format";

const RANGE_OPTIONS = [7, 30, 90] as const;
const EMPTY_COUNTS: SeverityCounts = {
  critical: 0,
  serious: 0,
  moderate: 0,
  minor: 0,
};

const WORKFLOW_STEPS = [
  { label: "Scan", to: "/scan" },
  { label: "Discover", to: "/scans" },
  { label: "Understand", to: "/issues" },
  { label: "Repair", to: "/repair" },
  { label: "Verify", to: "/sandbox" },
  { label: "Review", to: "/manual-reviews" },
] as const;

function StatusItem({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone: StatusTone;
}) {
  return (
    <div className="flex items-center gap-2">
      <StatusDot tone={tone} />
      <dt className="text-[10px] font-semibold uppercase tracking-[0.12em] text-mist-600">
        {label}
      </dt>
      <dd className="text-xs font-medium capitalize text-mist-200">{value}</dd>
    </div>
  );
}

export function DashboardPage() {
  const health = useHealth();
  const meta = useMeta();
  const [days, setDays] = useState(30);
  const [severity, setSeverity] = useState<Impact | "all">("all");
  const [selectedDay, setSelectedDay] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState(() => new Date());

  const overview = useApiResource((signal) => fetchAnalyticsOverview(days, signal), [days]);
  const trend = useApiResource((signal) => fetchAnalyticsTrends(days, "day", signal), [days]);
  const rules = useApiResource((signal) => fetchAnalyticsRules(days, 8, signal), [days]);
  const actionCenter = useApiResource((signal) => fetchActionCenter(6, signal), []);
  // Server-side filtered recent scans (no client-side limit=100 truncation)
  const recent = useApiResource(
    (signal) =>
      fetchScans(
        {
          days,
          impact: severity === "all" ? undefined : severity,
          date: selectedDay ?? undefined,
          limit: 6,
          offset: 0,
        },
        signal,
      ),
    [days, severity, selectedDay],
  );

  useEffect(() => {
    if (overview.data) setUpdatedAt(new Date());
  }, [overview.data]);

  const refreshing =
    overview.loading || trend.loading || rules.loading || actionCenter.loading || recent.loading;

  const refreshAll = () => {
    health.reload();
    meta.reload();
    overview.reload();
    trend.reload();
    rules.reload();
    actionCenter.reload();
    recent.reload();
  };

  const clearFilters = () => {
    setSeverity("all");
    setSelectedDay(null);
  };

  const severityCounts = overview.data?.issues_by_severity ?? EMPTY_COUNTS;
  const totalIssues =
    severityCounts.critical +
    severityCounts.serious +
    severityCounts.moderate +
    severityCounts.minor;
  const resolvedIssues = overview.data?.resolved_issues ?? 0;
  const verifiedRate = overview.data?.verified_repair_rate ?? null;
  const openCriticalSerious =
    overview.data?.open_critical_serious ??
    severityCounts.critical + severityCounts.serious;
  const openManualReviews =
    actionCenter.data?.open_manual_reviews_count ?? overview.data?.pending_manual_reviews ?? 0;

  const scopedRules = (rules.data ?? []).filter(
    (rule) => severity === "all" || rule.impact === severity,
  );

  const filterSummary = [
    `Last ${days} days`,
    severity === "all" ? null : `${severity} findings`,
    selectedDay ? formatDay(selectedDay) : null,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <div className="mx-auto max-w-7xl space-y-6 animate-rise">
      <PageHeader
        eyebrow="Overview"
        title="Accessibility overview"
        description={
          overview.data
            ? `Measured across ${overview.data.scans} stored scan${overview.data.scans === 1 ? "" : "s"} in the last ${days} days. Internal indicators only, not WCAG conformance.`
            : "Live status and remediation priorities from stored scans, verifications, and manual reviews."
        }
        actions={
          <>
            <div
              role="group"
              aria-label="Date range"
              className="inline-flex items-center gap-0.5 rounded-lg border border-white/[0.08] bg-ink-850/70 p-0.5"
            >
              {RANGE_OPTIONS.map((value) => (
                <button
                  key={value}
                  type="button"
                  onClick={() => {
                    setDays(value);
                    setSelectedDay(null);
                  }}
                  aria-pressed={days === value}
                  className={cn(
                    "al-focus rounded-md px-2.5 py-1.5 text-xs font-medium transition",
                    days === value
                      ? "bg-white/[0.09] text-mist-50"
                      : "text-mist-400 hover:text-mist-100",
                  )}
                >
                  {value}d
                </button>
              ))}
            </div>
            <Button
              variant="secondary"
              size="sm"
              onClick={refreshAll}
              disabled={refreshing}
              icon={
                <RefreshCw
                  className={refreshing ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"}
                  aria-hidden="true"
                />
              }
            >
              Refresh
            </Button>
            <Link to="/scan" className={buttonClass("primary", "sm")}>
              <ScanSearch className="h-3.5 w-3.5" aria-hidden="true" />
              New scan
            </Link>
          </>
        }
      />

      {/* Workflow & Runtime Strip */}
      <Card bodyClassName="px-4 py-2.5">
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2.5">
          <nav aria-label="Remediation workflow" className="flex flex-wrap items-center gap-1">
            {WORKFLOW_STEPS.map((step, idx) => (
              <span key={step.label} className="inline-flex items-center gap-1">
                <Link
                  to={step.to}
                  className="al-focus rounded-md px-2 py-1 text-xs font-medium text-mist-300 transition hover:bg-white/[0.05] hover:text-mist-50"
                >
                  {step.label}
                </Link>
                {idx < WORKFLOW_STEPS.length - 1 ? (
                  <ArrowRight aria-hidden="true" className="h-3 w-3 text-mist-600" />
                ) : null}
              </span>
            ))}
          </nav>

          <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5">
            <dl className="flex flex-wrap items-center gap-x-5 gap-y-1.5">
              {health.data ? (
                <>
                  <StatusItem
                    label="API"
                    value={health.data.status === "ok" ? "Healthy" : "Degraded"}
                    tone={health.data.status === "ok" ? "ok" : "warn"}
                  />
                  <StatusItem
                    label="DB"
                    value={health.data.db === "ok" ? "Connected" : "Error"}
                    tone={health.data.db === "ok" ? "ok" : "danger"}
                  />
                  <StatusItem
                    label="Browser"
                    value={health.data.browser.status}
                    tone={
                      health.data.browser.status === "running"
                        ? "ok"
                        : health.data.browser.status === "error"
                          ? "danger"
                          : "warn"
                    }
                  />
                  <StatusItem
                    label="AI"
                    value={health.data.provider === "null" ? "Offline" : health.data.provider}
                    tone="idle"
                  />
                </>
              ) : health.loading ? (
                <div className="sr-only">
                  <dt>Runtime</dt>
                  <dd>Loading</dd>
                </div>
              ) : (
                <div>
                  <dt className="sr-only">Runtime</dt>
                  <dd className="text-xs text-moderate-300">Runtime unavailable</dd>
                </div>
              )}
            </dl>
            {health.loading && !health.data ? <Skeleton className="h-4 w-56" /> : null}
            <span className="text-[11px] text-mist-600">{formatClockTime(updatedAt)}</span>
          </div>
        </div>
      </Card>

      {/* A. Overview KPIs */}
      <section aria-labelledby="kpi-heading" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="kpi-heading" className="text-sm font-semibold text-mist-100">
            Overview
          </h2>
          <div className="flex flex-wrap gap-2">
            <Link to="/repair" className={buttonClass("secondary", "sm")}>
              <Wand2 className="h-3.5 w-3.5" aria-hidden="true" />
              AI Repair Studio
            </Link>
            <Link to="/sandbox" className={buttonClass("secondary", "sm")}>
              <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />
              Repair Sandbox
            </Link>
          </div>
        </div>

        {overview.error ? (
          <ErrorState
            error={overview.error}
            title="Overview metrics unavailable"
            onRetry={overview.reload}
          />
        ) : overview.loading && !overview.data ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
            {Array.from({ length: 6 }, (_, i) => (
              <Skeleton key={i} className="h-[118px] rounded-xl" />
            ))}
          </div>
        ) : overview.data ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
            <KpiCard
              label="Total scans"
              value={overview.data.scans}
              hint={`${overview.data.completed} done · ${overview.data.failed} failed`}
              icon={<ScanSearch className="h-4 w-4" aria-hidden="true" />}
              to="/scans"
              actionLabel="Open scans"
            />
            <KpiCard
              label="Issues"
              value={totalIssues}
              hint={`${severityCounts.moderate} mod · ${severityCounts.minor} minor`}
              icon={<AlertTriangle className="h-4 w-4" aria-hidden="true" />}
              to="/issues"
              actionLabel="Open issues"
            />
            <KpiCard
              label="Critical & serious"
              value={openCriticalSerious}
              hint={`${severityCounts.critical} crit · ${severityCounts.serious} serious`}
              icon={<Bug className="h-4 w-4" aria-hidden="true" />}
              to="/issues?impact=critical"
              tone={severityCounts.critical > 0 ? "critical" : "ok"}
              actionLabel="Open critical and serious issues"
            />
            <KpiCard
              label="Verified repairs"
              value={resolvedIssues}
              hint="Pass only, 0 new issues"
              icon={<CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
              to="/sandbox"
              tone="ok"
              actionLabel="Open Repair Sandbox"
            />
            <KpiCard
              label="Verified rate"
              value={verifiedRate === null ? "—" : `${verifiedRate.toFixed(1)}%`}
              hint={totalIssues === 0 ? "No issues in range" : `${resolvedIssues}/${totalIssues} verified`}
              icon={<Percent className="h-4 w-4" aria-hidden="true" />}
              to="/analytics"
              tone="accent"
              actionLabel="Open analytics"
            />
            <KpiCard
              label="Manual reviews"
              value={openManualReviews}
              hint="Open across all scans"
              icon={<ClipboardCheck className="h-4 w-4" aria-hidden="true" />}
              to="/manual-reviews"
              tone={openManualReviews > 0 ? "warn" : "default"}
              actionLabel="Open Manual Reviews"
            />
          </div>
        ) : null}
      </section>

      {/* C + D. Recent Activity & Action Centre */}
      <div className="grid gap-4 xl:grid-cols-[1.45fr_1fr]">
        <RecentScansCard
          scans={recent.data?.items ?? []}
          totalInRange={recent.data?.total ?? 0}
          filterSummary={filterSummary}
          onClearFilters={clearFilters}
          loading={recent.loading}
          error={recent.error}
          onRetry={recent.reload}
        />

        <ActionCentreCard
          data={actionCenter.data}
          loading={actionCenter.loading}
          error={actionCenter.error}
          onRetry={actionCenter.reload}
        />
      </div>

      {/* B. Accessibility Health */}
      <section aria-labelledby="health-heading" className="space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2 id="health-heading" className="text-sm font-semibold text-mist-100">
              Accessibility health
            </h2>
            <p className="text-xs text-mist-500">
              Average Health Score:{" "}
              <span className="font-mono text-mist-200">
                {overview.data?.avg_score != null ? Math.round(overview.data.avg_score) : "—"}
              </span>
              {overview.data?.score_delta != null
                ? ` (${overview.data.score_delta > 0 ? "+" : ""}${overview.data.score_delta.toFixed(1)} vs prior ${days}d)`
                : ""}
            </p>
          </div>
          <Link to="/analytics" className={buttonClass("secondary", "sm")}>
            Full analytics
            <ArrowRight className="h-3 w-3" aria-hidden="true" />
          </Link>
        </div>

        {overview.data && overview.data.scans === 0 ? (
          <EmptyState
            icon={<ScanSearch className="h-5 w-5" aria-hidden="true" />}
            title="No scan data in this range"
            description="Run a scan or select a wider date range to populate trends and rule frequency."
            action={
              <Link to="/scan" className={buttonClass("primary")}>
                Start a scan
              </Link>
            }
          />
        ) : (
          <div className="grid gap-4 lg:grid-cols-3">
            <Card
              title="Health score trend"
              description="Average internal Health Score of completed scans per day."
              actions={<Badge tone="muted">Last {days}d</Badge>}
              className="lg:col-span-2"
            >
              {trend.loading && !trend.data ? (
                <Skeleton className="h-56 rounded-xl" />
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
              title="Severity & verification"
              description="Filter recent scans and top rules by axe impact."
            >
              {overview.loading && !overview.data ? (
                <Skeleton className="h-44 rounded-xl" />
              ) : overview.data ? (
                <div className="space-y-4">
                  <SeverityBarChart
                    counts={severityCounts}
                    active={severity === "all" ? null : severity}
                    onSelect={(value) => setSeverity(value ?? "all")}
                  />
                  <div className="border-t border-white/[0.06] pt-4">
                    <ResolutionBar resolved={resolvedIssues} total={totalIssues} />
                  </div>
                </div>
              ) : null}
            </Card>

            <Card
              title="Frequently detected rules"
              description="Most common axe rule failures in this range."
              className="lg:col-span-3"
              actions={
                severity !== "all" ? (
                  <button
                    type="button"
                    onClick={() => setSeverity("all")}
                    className="al-focus text-xs text-mist-400 hover:text-mist-100 hover:underline"
                  >
                    Clear severity
                  </button>
                ) : undefined
              }
            >
              {rules.loading && !rules.data ? (
                <Skeleton className="h-44 rounded-xl" />
              ) : rules.error ? (
                <ErrorState error={rules.error} onRetry={rules.reload} title="Rules unavailable" />
              ) : (
                <TopRulesChart
                  rules={scopedRules}
                  severityFilter={severity === "all" ? null : severity}
                />
              )}
            </Card>
          </div>
        )}
      </section>

      <p className="flex items-start gap-2 rounded-xl border border-white/[0.06] bg-ink-900/40 px-4 py-3 text-[11px] leading-relaxed text-mist-500">
        <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-mist-600" aria-hidden="true" />
        <span>
          {meta.data?.disclaimer ??
            "Automated checks cover part of WCAG 2.1 A/AA. They do not prove conformance. Health Score is an internal indicator, not a WCAG certification."}
        </span>
      </p>
    </div>
  );
}
