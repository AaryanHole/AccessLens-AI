import {
  ArrowLeft,
  ArrowRight,
  ListChecks,
  RefreshCw,
  ScanSearch,
  ShieldCheck,
  Wand2,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { ApiError } from "@/api/client";
import { explainIssue, fetchIssue } from "@/api/issues";
import { fetchScan, fetchScanIssues } from "@/api/scans";
import type { Explanation } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { RepairWorkspace } from "@/components/repair/RepairWorkspace";
import { ScanPicker } from "@/components/repair/ScanPicker";
import { SeverityBadge } from "@/components/scan/SeverityBadge";
import { Button, Card, EmptyState, ErrorState, Skeleton } from "@/components/ui";
import { useApiResource } from "@/hooks/useApiResource";

function wcagCriteria(tags: string[]): string[] {
  return tags
    .filter((tag) => /^wcag\d{3}$/.test(tag))
    .map((tag) => `${tag[4]}.${tag[5]}.${tag[6]}`);
}

export function RepairStudioPage() {
  const [searchParams, setSearchParams] = useSearchParams();

  const selectedScanId = searchParams.get("scanId") ?? null;
  const selectedIssueId = searchParams.get("issueId") ?? null;

  // Bumped by Refresh so the scan picker reloads its current search and page.
  const [pickerRefresh, setPickerRefresh] = useState(0);

  const scan = useApiResource(
    (signal) => {
      if (!selectedScanId) return Promise.resolve(null);
      return fetchScan(selectedScanId, signal);
    },
    [selectedScanId],
  );

  const scanIssues = useApiResource(
    (signal) => {
      if (!selectedScanId || !scan.data || scan.data.status !== "completed") {
        return Promise.resolve({ items: [], total: 0, limit: 0, offset: 0 });
      }
      return fetchScanIssues(selectedScanId, signal);
    },
    [selectedScanId, scan.data?.status],
  );

  const issue = useApiResource(
    (signal) => {
      if (!selectedIssueId) return Promise.resolve(null);
      return fetchIssue(selectedIssueId, signal);
    },
    [selectedIssueId],
  );

  const [explanation, setExplanation] = useState<Explanation | null>(null);
  const [explaining, setExplaining] = useState(false);
  const [explainError, setExplainError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (issue.data) {
      setExplanation(issue.data.explanation ?? null);
      setExplainError(null);
      setNotice(null);
    }
  }, [issue.data]);

  // A deep link to a finding carries its own scan. Fill the selector from it.
  useEffect(() => {
    if (selectedScanId || !issue.data) return;
    setSearchParams(
      (prev) => {
        prev.set("scanId", issue.data!.scan.id);
        return prev;
      },
      { replace: true },
    );
  }, [selectedScanId, issue.data, setSearchParams]);

  // On a phone the findings list sits above the workspace, so a pick must bring
  // the repair steps into view.
  useEffect(() => {
    if (!selectedIssueId) return;
    if (!window.matchMedia("(max-width: 1023px)").matches) return;
    document
      .getElementById("repair-workspace")
      ?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [selectedIssueId]);

  const onExplain = useCallback(
    async (force: boolean): Promise<void> => {
      if (!selectedIssueId || explaining) return;

      setExplaining(true);
      setExplainError(null);
      setNotice(null);
      const current = explanation;

      try {
        const result = await explainIssue(selectedIssueId, { force });
        setExplanation(result);
      } catch (cause) {
        const error =
          cause instanceof ApiError
            ? cause
            : new ApiError(
                "The explanation could not be generated.",
                "NETWORK_ERROR",
                0,
                null,
              );

        if (error.code === "AI_UNAVAILABLE" && current === null) {
          try {
            const fallback = await explainIssue(selectedIssueId, {
              provider: "null",
              force,
            });
            setExplanation(fallback);
            setNotice(
              "The configured AI provider is unavailable, so this explanation came from the deterministic offline provider.",
            );
          } catch (fallbackCause) {
            setExplainError(
              fallbackCause instanceof ApiError ? fallbackCause : error,
            );
          }
        } else {
          setExplainError(error);
        }
      } finally {
        setExplaining(false);
      }
    },
    [selectedIssueId, explaining, explanation],
  );

  const onPickScan = useCallback(
    (scanId: string) => {
      setSearchParams((prev) => {
        if (scanId) prev.set("scanId", scanId);
        else prev.delete("scanId");
        prev.delete("issueId");
        return prev;
      });
    },
    [setSearchParams],
  );

  const onPickIssue = useCallback(
    (issueId: string) => {
      setSearchParams((prev) => {
        prev.set("issueId", issueId);
        return prev;
      });
    },
    [setSearchParams],
  );

  const findings = scanIssues.data?.items ?? [];
  const noFindings =
    selectedScanId !== null &&
    scan.data?.status === "completed" &&
    !scanIssues.loading &&
    !scanIssues.error &&
    findings.length === 0;

  return (
    <div className="mx-auto max-w-7xl space-y-5 animate-rise">
      <div className="flex flex-wrap items-center gap-4">
        <Link
          to="/scans"
          className="al-focus inline-flex items-center gap-1.5 text-xs text-mist-500 hover:text-mist-200"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          Full scan history
        </Link>
        <Link
          to="/simulator"
          className="al-focus inline-flex items-center gap-1.5 text-xs text-mist-500 hover:text-mist-200"
        >
          Try a teaching fixture
        </Link>
      </div>

      <PageHeader
        eyebrow="REPAIR + VERIFY"
        title="AI Repair Studio"
        description="Choose a stored finding, understand it, generate a validated patch, review the code, apply it to an isolated sandbox copy, and check the result with real axe runs. The live website is never changed."
        actions={
          <Button
            variant="secondary"
            onClick={() => {
              setPickerRefresh((value) => value + 1);
              scan.reload();
              scanIssues.reload();
              issue.reload();
            }}
            icon={
              <RefreshCw
                className={scanIssues.loading || issue.loading ? "h-4 w-4 animate-spin" : "h-4 w-4"}
                aria-hidden="true"
              />
            }
          >
            Refresh data
          </Button>
        }
      />

      {issue.error && selectedIssueId && !issue.data ? (
        <div className="space-y-3">
          <ErrorState
            error={issue.error}
            onRetry={issue.reload}
            title="This finding could not be loaded"
          />
          <Button variant="secondary" size="sm" onClick={() => onPickScan(selectedScanId ?? "")}>
            Back to the findings list
          </Button>
        </div>
      ) : scan.error && selectedScanId && !scan.data ? (
        <div className="space-y-3">
          <ErrorState
            error={scan.error}
            onRetry={scan.reload}
            title="This scan could not be loaded"
          />
          <Button variant="secondary" size="sm" onClick={() => onPickScan("")}>
            Choose another scan
          </Button>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-[19rem_minmax(0,1fr)] xl:grid-cols-[22rem_minmax(0,1fr)]">
          <aside
            aria-label="Scan and finding picker"
            className="min-w-0 space-y-4"
          >
            <div
              id="repair-step-select"
              tabIndex={-1}
              className="al-focus min-w-0 scroll-mt-24 space-y-4"
            >
              <ScanPicker
                selectedScanId={selectedScanId}
                selectedScan={scan.data}
                onPickScan={onPickScan}
                refreshToken={pickerRefresh}
              />

              <Card
                title={
                  <span className="flex items-center gap-2">
                    <ListChecks className="h-4 w-4 text-accent-300" aria-hidden="true" />
                    Detected issues
                  </span>
                }
                description={
                  selectedScanId
                    ? scanIssues.loading
                      ? "Loading findings…"
                      : `${findings.length} finding${findings.length === 1 ? "" : "s"} · severity and WCAG criterion`
                    : "Choose a scan to see its findings."
                }
              >
                {!selectedScanId ? (
                  <p className="flex items-center gap-2 rounded-xl border border-dashed border-white/10 px-3 py-4 text-xs text-mist-500">
                    <ScanSearch className="h-4 w-4 shrink-0" aria-hidden="true" />
                    No scan selected.
                  </p>
                ) : scanIssues.error ? (
                  <ErrorState
                    error={scanIssues.error}
                    onRetry={scanIssues.reload}
                    title="Issues unavailable"
                  />
                ) : scanIssues.loading && !scanIssues.data ? (
                  <div className="space-y-2">
                    <Skeleton className="h-20 rounded-xl" />
                    <Skeleton className="h-20 rounded-xl" />
                    <Skeleton className="h-20 rounded-xl" />
                  </div>
                ) : scan.data && scan.data.status !== "completed" ? (
                  <div className="space-y-2 rounded-xl border border-white/[0.06] bg-ink-900/50 px-3 py-4 text-xs leading-relaxed text-mist-500">
                    <p>
                      This scan is {scan.data.status}, so it has no stored findings to repair yet.
                    </p>
                    {scan.data.error ? (
                      <p className="text-critical-300">{scan.data.error.message}</p>
                    ) : null}
                    <Link
                      to={`/scans/${scan.data.id}`}
                      className="al-focus inline-flex items-center gap-1 text-accent-300 underline-offset-2 hover:underline"
                    >
                      Open scan detail
                      <ArrowRight className="h-3 w-3" aria-hidden="true" />
                    </Link>
                  </div>
                ) : noFindings ? (
                  <p className="rounded-xl border border-white/[0.06] bg-ink-900/50 px-3 py-4 text-xs leading-relaxed text-mist-500">
                    axe reported no findings for this scan. There is nothing to repair here.
                  </p>
                ) : (
                  <ul className="max-h-[26rem] space-y-2 overflow-y-auto pr-1 lg:max-h-[calc(100vh-22rem)]">
                    {findings.map((item) => {
                      const active = item.id === selectedIssueId;
                      const criteria = wcagCriteria(item.wcag_tags);
                      return (
                        <li key={item.id}>
                          <button
                            type="button"
                            onClick={() => onPickIssue(item.id)}
                            aria-pressed={active}
                            className={`al-focus w-full rounded-xl border px-3 py-2.5 text-left transition ${
                              active
                                ? "border-accent-400/45 bg-accent-400/[0.07]"
                                : "border-white/[0.06] bg-ink-900/50 hover:border-white/[0.14] hover:bg-white/[0.03]"
                            }`}
                          >
                            <span className="flex flex-wrap items-center justify-between gap-1.5">
                              <SeverityBadge impact={item.impact} />
                              <span className="text-[10px] text-mist-600">
                                {item.node_count} node{item.node_count === 1 ? "" : "s"}
                              </span>
                            </span>
                            <span className="mt-1 block text-xs font-medium leading-snug text-mist-200">
                              {item.title}
                            </span>
                            <span className="mt-1 flex flex-wrap items-center gap-1.5">
                              <code className="font-mono text-[10px] text-mist-500">
                                {item.rule_id}
                              </code>
                              {criteria.length > 0 ? (
                                <span className="rounded bg-white/[0.06] px-1 py-0.5 font-mono text-[10px] text-mist-400">
                                  SC {criteria.join(", ")}
                                </span>
                              ) : null}
                            </span>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </Card>
            </div>
          </aside>

          <div id="repair-workspace" className="min-w-0 scroll-mt-20">
            {issue.loading && !issue.data ? (
              <div className="space-y-4">
                <Skeleton className="h-24 rounded-2xl" />
                <Skeleton className="h-48 rounded-2xl" />
                <Skeleton className="h-32 rounded-2xl" />
              </div>
            ) : issue.data ? (
              <div className="space-y-4">
                <Card
                  title={
                    <span className="flex flex-wrap items-center gap-2">
                      <Wand2 className="h-4 w-4 text-accent-300" aria-hidden="true" />
                      {issue.data.title}
                    </span>
                  }
                  description={
                    <span className="flex flex-wrap items-center gap-2">
                      <code className="font-mono text-[11px] text-mist-400">
                        {issue.data.rule_id}
                      </code>
                      <span>·</span>
                      <span className="font-mono text-[11px]">
                        {issue.data.principle ?? "not mapped"}
                      </span>
                      <span>·</span>
                      <span>
                        {issue.data.node_count} node
                        {issue.data.node_count === 1 ? "" : "s"}
                      </span>
                    </span>
                  }
                  actions={
                    <div className="flex flex-wrap items-center gap-2">
                      <SeverityBadge impact={issue.data.impact} />
                      <Link
                        to={`/scans/${issue.data.scan.id}`}
                        className="al-focus text-[11px] text-accent-300 underline-offset-2 hover:underline"
                      >
                        Open scan
                      </Link>
                    </div>
                  }
                >
                  <p className="text-xs leading-relaxed text-mist-500">
                    Repairing{" "}
                    <span className="text-mist-300">
                      {issue.data.scan.page_title || issue.data.scan.target_input}
                    </span>
                    . Work through the steps below. You can switch findings at any time; each
                    finding keeps its own repairs and results.
                  </p>
                </Card>

                <RepairWorkspace
                  issue={issue.data}
                  explanation={explanation}
                  explaining={explaining}
                  explainError={explainError}
                  notice={notice}
                  onExplain={(force) => void onExplain(force)}
                />
              </div>
            ) : (
              <EmptyState
                icon={<Wand2 className="h-5 w-5" aria-hidden="true" />}
                title="Pick a finding to repair"
                description="Choose a scan on the left, then a finding. The studio shows the evidence, explains the impact, generates a validated patch, previews it in the sandbox and runs the checks."
                action={
                  selectedScanId ? (
                    <p className="text-xs text-mist-500">
                      {scan.loading && !scan.data
                        ? "Loading the selected scan…"
                        : scan.data && scan.data.status !== "completed"
                          ? `This scan is ${scan.data.status}. Open it for progress, or pick a completed scan on the left.`
                          : findings.length > 0
                            ? "Select one of the detected issues on the left."
                            : scanIssues.loading
                              ? "Loading findings…"
                              : "This scan has no findings to repair."}
                    </p>
                  ) : (
                    <p className="text-xs text-mist-500">
                      Start with the scan selector on the left.
                    </p>
                  )
                }
              />
            )}
          </div>
        </div>
      )}

      <Card
        title={
          <span className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-accent-300" aria-hidden="true" />
            How the studio stays safe and honest
          </span>
        }
        description="What you see is measured, and no change ever reaches the live website."
      >
        <ul className="grid gap-2 text-xs leading-relaxed text-mist-400 sm:grid-cols-2">
          <li>
            Generation and verification reuse the stored finding, the offline rulebook or your
            configured Gemini, and the pinned axe-core 4.14.1 bundle.
          </li>
          <li>
            A patch is rejected before execution if it contains scripts, event handlers, frames,
            forms, external references or malformed markup.
          </li>
          <li>
            The sandbox rebuilds the captured local copy, applies the patch there, and aborts every
            non-<code className="font-mono">data:</code> request. The live site is not contacted.
          </li>
          <li>
            A pass means the target rule has no nodes left and no new rule fails in that local
            reconstruction. It is not a WCAG conformance claim.
          </li>
        </ul>
      </Card>
    </div>
  );
}
