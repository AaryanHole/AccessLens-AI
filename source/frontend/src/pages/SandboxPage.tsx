import { Accessibility, ArrowRight, FlaskConical, ShieldCheck, Wand2 } from "lucide-react";
import { Link } from "react-router-dom";

import { fetchActionCenter } from "@/api/analytics";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, buttonClass, Card, EmptyState, ErrorState, Skeleton } from "@/components/ui";
import { useApiResource } from "@/hooks/useApiResource";
import { formatDateTime } from "@/lib/format";

export function SandboxPage() {
  const actionCenter = useApiResource((signal) => fetchActionCenter(12, signal), []);

  const unverified = actionCenter.data?.unverified_repairs ?? [];
  const failed = actionCenter.data?.failed_verifications ?? [];

  return (
    <div className="mx-auto max-w-7xl space-y-6 animate-rise">
      <PageHeader
        eyebrow="Remediation"
        title="Repair Sandbox"
        description="Isolated offline verification hub. Patches run inside a sanitised local document with strict nonce CSP and blocked external network requests."
        actions={
          <>
            <Link to="/simulator" className={buttonClass("secondary")}>
              <Accessibility className="h-4 w-4" aria-hidden="true" />
              Experience Simulator
            </Link>
            <Link to="/repair" className={buttonClass("primary")}>
              <Wand2 className="h-4 w-4" aria-hidden="true" />
              Open Repair Studio
            </Link>
          </>
        }
      />

      <Card bodyClassName="flex flex-wrap items-center justify-between gap-3 py-3">
        <div className="flex items-center gap-2 text-xs text-mist-300">
          <ShieldCheck className="h-4 w-4 text-accent-400" aria-hidden="true" />
          <span>
            Sandbox previews and verification never touch live websites. Launch any finding below to
            inspect before/after DOM diffs and run two-pass axe-core checks.
          </span>
        </div>
        <Badge tone="muted">Isolated local copy</Badge>
      </Card>

      {actionCenter.loading && !actionCenter.data ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Skeleton className="h-64 rounded-2xl" />
          <Skeleton className="h-64 rounded-2xl" />
        </div>
      ) : actionCenter.error ? (
        <ErrorState
          error={actionCenter.error}
          title="Sandbox queue unavailable"
          onRetry={actionCenter.reload}
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card
            title={`Unverified repairs (${actionCenter.data?.unverified_repairs_count ?? 0})`}
            description="Generated patches waiting for sandbox preview and verification."
            bodyClassName={unverified.length === 0 ? "p-4" : "p-0"}
          >
            {unverified.length === 0 ? (
              <EmptyState
                icon={<FlaskConical className="h-5 w-5" aria-hidden="true" />}
                title="No unverified patches"
                description="Generate a repair in AI Repair Studio to preview and verify it in the isolated sandbox."
                action={
                  <Link to="/repair" className={buttonClass("secondary")}>
                    Open Repair Studio
                  </Link>
                }
              />
            ) : (
              <ul className="divide-y divide-white/[0.06]">
                {unverified.map((rep) => (
                  <li key={rep.id} className="flex items-center justify-between gap-3 px-5 py-3">
                    <div className="min-w-0">
                      <p className="truncate font-mono text-xs font-medium text-mist-100">
                        {rep.rule_id}
                      </p>
                      <p className="mt-0.5 text-[11px] text-mist-500">
                        {rep.patch_kind} · {rep.provider} · {formatDateTime(rep.created_at)}
                      </p>
                    </div>
                    <Link
                      to={`/repair?scanId=${encodeURIComponent(rep.scan_id)}&issueId=${encodeURIComponent(rep.issue_id)}#preview`}
                      className={buttonClass("secondary", "sm")}
                    >
                      Open in sandbox
                      <ArrowRight className="h-3 w-3" aria-hidden="true" />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card
            title={`Failed & partial verifications (${actionCenter.data?.failed_verifications_count ?? 0})`}
            description="Latest verification attempts that did not achieve a clean pass."
            bodyClassName={failed.length === 0 ? "p-4" : "p-0"}
          >
            {failed.length === 0 ? (
              <EmptyState
                icon={<ShieldCheck className="h-5 w-5" aria-hidden="true" />}
                title="No failed or partial verifications"
                description="Any patch that leaves violations or introduces regressions appears here for re-review."
              />
            ) : (
              <ul className="divide-y divide-white/[0.06]">
                {failed.map((ver) => (
                  <li key={ver.id} className="flex items-center justify-between gap-3 px-5 py-3">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="truncate font-mono text-xs font-medium text-mist-100">
                          {ver.rule_id}
                        </span>
                        <Badge tone={ver.status === "partial" ? "warn" : "danger"}>
                          {ver.status}
                        </Badge>
                      </div>
                      <p className="mt-0.5 text-[11px] text-mist-500">
                        {ver.nodes_resolved}/{ver.nodes_total} resolved · {ver.new_violations} new
                        issue{ver.new_violations === 1 ? "" : "s"}
                      </p>
                    </div>
                    <Link
                      to={`/repair?scanId=${encodeURIComponent(ver.scan_id)}&issueId=${encodeURIComponent(ver.issue_id)}#verify`}
                      className={buttonClass("secondary", "sm")}
                    >
                      View result
                      <ArrowRight className="h-3 w-3" aria-hidden="true" />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
