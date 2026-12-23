import { ArrowLeft, ExternalLink, Wand2 } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";

import { ApiError } from "@/api/client";
import { explainIssue, fetchIssue } from "@/api/issues";
import type { Explanation, IssueDetail } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { ExplanationCard } from "@/components/repair/ExplanationCard";
import { ElementPreview } from "@/components/scan/ElementPreview";
import { SeverityBadge } from "@/components/scan/SeverityBadge";
import { Badge, buttonClass, Card, EmptyState, ErrorState, Skeleton } from "@/components/ui";
import { useApiResource } from "@/hooks/useApiResource";

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4">
      <dt className="shrink-0 text-xs text-mist-500">{label}</dt>
      <dd className="text-right text-xs text-mist-200">{children}</dd>
    </div>
  );
}

export function IssueDetailPage() {
  const { issueId } = useParams<{ issueId: string }>();
  const issue = useApiResource<IssueDetail>(
    (signal) => {
      if (!issueId) {
        return Promise.reject(
          new ApiError("The issue id is missing.", "NOT_FOUND", 404, null),
        );
      }
      return fetchIssue(issueId, signal);
    },
    [issueId],
  );

  const [explanation, setExplanation] = useState<Explanation | null>(null);
  const [explaining, setExplaining] = useState(false);
  const [explainError, setExplainError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    setExplanation(issue.data?.explanation ?? null);
    setExplainError(null);
    setNotice(null);
  }, [issue.data]);

  const onExplain = async (force: boolean): Promise<void> => {
    if (!issueId || explaining) return;

    setExplaining(true);
    setExplainError(null);
    setNotice(null);
    const current = explanation;

    try {
      const result = await explainIssue(issueId, { force });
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

      // A cloud provider that is unavailable must not cost the reader the offline
      // explanation. Only fall back when there is nothing saved to lose.
      if (error.code === "AI_UNAVAILABLE" && current === null) {
        try {
          const fallback = await explainIssue(issueId, { provider: "null", force });
          setExplanation(fallback);
          setNotice(
            "The configured AI provider is unavailable, so this explanation came from the deterministic offline provider.",
          );
        } catch (fallbackCause) {
          setExplainError(fallbackCause instanceof ApiError ? fallbackCause : error);
        }
      } else {
        setExplainError(error);
      }
    } finally {
      setExplaining(false);
    }
  };

  if (issue.error && !issue.data) {
    return (
      <div className="mx-auto max-w-4xl space-y-6 animate-rise">
        <Link
          to="/scans"
          className="al-focus inline-flex items-center gap-1.5 text-xs text-mist-500 hover:text-mist-200"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          All scans
        </Link>
        <ErrorState
          error={issue.error}
          onRetry={issue.reload}
          title="This issue could not be loaded"
        />
      </div>
    );
  }

  if (!issue.data) {
    return (
      <div className="mx-auto max-w-5xl space-y-4 animate-rise">
        <Skeleton className="h-10 w-2/3 rounded-xl" />
        <Skeleton className="h-64 rounded-2xl" />
      </div>
    );
  }

  const data = issue.data;
  const wcagTags = data.wcag_tags.filter((tag) => tag.startsWith("wcag") && tag.length >= 5);

  return (
    <div className="mx-auto max-w-5xl space-y-6 animate-rise">
      <Link
        to={`/scans/${data.scan.id}`}
        className="al-focus inline-flex items-center gap-1.5 text-xs text-mist-500 hover:text-mist-200"
      >
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
        Back to {data.scan.page_title || data.scan.target_input}
      </Link>

      <PageHeader
        eyebrow="UNDERSTAND + REPAIR"
        title={data.title}
        description={
          <span className="font-mono text-xs break-all text-mist-500">{data.rule_id}</span>
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge impact={data.impact} />
            <Link
              to={`/repair?scanId=${data.scan.id}&issueId=${data.id}`}
              className={buttonClass("secondary", "sm")}
            >
              <Wand2 className="h-4 w-4" aria-hidden="true" />
              Open in Repair Studio
            </Link>
          </div>
        }
      />

      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="muted" className="font-mono">
          {data.rule_id}
        </Badge>
        {data.principle ? <Badge tone="neutral">WCAG: {data.principle}</Badge> : null}
        <Badge tone="muted">
          {data.node_count} {data.node_count === 1 ? "node" : "nodes"}
        </Badge>
        <Badge tone="muted">Health cost {data.health_cost}</Badge>
        {wcagTags.slice(0, 6).map((tag) => (
          <Badge key={tag} tone="muted" className="font-mono">
            {tag}
          </Badge>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-[1.35fr_1fr]">
        <div className="min-w-0 space-y-4">
          <ExplanationCard
            explanation={explanation}
            loading={explaining}
            error={explainError}
            notice={notice}
            onExplain={(force) => void onExplain(force)}
          />

          <Card
            title="Element evidence"
            description="Captured from the scanned page. Markup is shown as escaped text, never rendered."
          >
            {data.nodes.length === 0 ? (
              <EmptyState
                title="No node evidence stored"
                description="This issue was recorded without per-node evidence, so there is nothing to show here."
              />
            ) : (
              <div className="grid gap-3 md:grid-cols-2">
                {data.nodes.map((node) => (
                  <ElementPreview key={node.id} scanId={data.scan.id} node={node} />
                ))}
              </div>
            )}
          </Card>
        </div>

        <div className="min-w-0 space-y-4">
          <Card title="The finding">
            <dl className="space-y-3">
              <Fact label="Rule">
                <code className="font-mono">{data.rule_id}</code>
              </Fact>
              <Fact label="Impact">
                <SeverityBadge impact={data.impact} />
              </Fact>
              <Fact label="Principle">{data.principle ?? "Not mapped"}</Fact>
              <Fact label="Affected nodes">{data.node_count}</Fact>
              <Fact label="Health cost">−{data.health_cost}</Fact>
              <Fact label="Scan">
                <Link
                  to={`/scans/${data.scan.id}`}
                  className="al-focus text-accent-300 underline-offset-2 hover:underline"
                >
                  {data.scan.page_title || data.scan.target_input}
                </Link>
              </Fact>
              <Fact label="Health score">
                {data.scan.score === null ? "Not scored" : data.scan.score}
              </Fact>
              <Fact label="WCAG level">{data.scan.wcag_level}</Fact>
            </dl>

            {data.description ? (
              <p className="mt-4 border-t border-white/[0.06] pt-3 text-xs leading-relaxed text-mist-400">
                {data.description}
              </p>
            ) : null}

            {data.help_url ? (
              <a
                href={data.help_url}
                target="_blank"
                rel="noreferrer"
                className="al-focus mt-3 inline-flex items-center gap-1 text-xs text-accent-300 underline-offset-2 hover:underline"
              >
                Rule documentation
                <ExternalLink className="h-3 w-3" aria-hidden="true" />
              </a>
            ) : null}
          </Card>

          <Card title="What automation cannot decide">
            <p className="text-sm leading-relaxed text-mist-400">
              axe-core catches part of WCAG 2.1 A/AA. It cannot judge whether the page makes
              sense to a person, whether focus order matches the visual order, or whether a
              screen reader announcement is understandable. Use the manual test above and
              check the page with a keyboard and a screen reader.
            </p>
          </Card>
        </div>
      </div>

      <Card
        title={
          <span className="flex items-center gap-2">
            <Wand2 className="h-4 w-4 text-accent-300" aria-hidden="true" />
            Repair in AI Repair Studio
          </span>
        }
        description="Repairs have one workspace: the step-by-step AI Repair Studio. Generate a validated patch, review the diff, preview it in the sandbox, apply it, then run real before/after checks."
        actions={
          <Link
            to={`/repair?scanId=${data.scan.id}&issueId=${data.id}`}
            className={buttonClass("primary", "sm")}
          >
            <Wand2 className="h-4 w-4" aria-hidden="true" />
            Open in Repair Studio
          </Link>
        }
      >
        <p className="text-xs leading-relaxed text-mist-500">
          {data.repairs.length > 0
            ? `${data.repairs.length} stored repair attempt${data.repairs.length === 1 ? "" : "s"} for this finding. Open the studio to continue with this scan and finding already selected.`
            : "No repair has been generated for this finding yet. The studio opens with this scan and finding already selected."}
        </p>
      </Card>
    </div>
  );
}
