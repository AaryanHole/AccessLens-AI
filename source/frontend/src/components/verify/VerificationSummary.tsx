import { AlertTriangle, Check, CheckCircle2, X, XCircle } from "lucide-react";
import type { ReactNode } from "react";

import type { Verification, VerificationStatus } from "@/api/types";
import { Badge, type BadgeTone } from "@/components/ui";
import { formatDateTime, formatDuration } from "@/lib/format";

import { BeforeAfterPane } from "./BeforeAfterPane";

const STATUS: Record<
  VerificationStatus,
  { label: string; tone: BadgeTone; icon: ReactNode; headline: string }
> = {
  pass: {
    label: "Pass",
    tone: "ok",
    icon: <CheckCircle2 className="h-4 w-4" aria-hidden="true" />,
    headline: "The targeted finding is resolved with no new violations.",
  },
  partial: {
    label: "Partial",
    tone: "warn",
    icon: <AlertTriangle className="h-4 w-4" aria-hidden="true" />,
    headline: "The trial did not produce a clean pass: remaining or newly introduced issues are listed below.",
  },
  fail: {
    label: "Fail",
    tone: "danger",
    icon: <XCircle className="h-4 w-4" aria-hidden="true" />,
    headline: "The patch did not improve the targeted finding.",
  },
  error: {
    label: "Not verified",
    tone: "neutral",
    icon: <AlertTriangle className="h-4 w-4" aria-hidden="true" />,
    headline: "The sandbox could not complete an honest comparison.",
  },
};

const SEMANTIC_CHECK_LABELS: Record<string, string> = {
  axe_resolved: "Target rule resolved in the sandbox",
  target_modified: "Target element actually changed",
  preservation_ok: "Unrelated content preserved",
  accessible_name_ok: "Accessible name is specific",
  widget_and_keyboard_ok: "Widget keyboard behavior intact",
  references_valid: "No broken ARIA or label references",
  zero_new_violations: "No new violations introduced",
  viewport_semantics_ok: "Viewport semantics preserved",
};

interface VerificationSummaryProps {
  verification: Verification;
  scanId: string;
}

export function VerificationSummary({ verification, scanId }: VerificationSummaryProps) {
  const meta = STATUS[verification.status];
  const evidence = verification.evidence;
  const beforeNodes = evidence?.target_before ?? verification.nodes_total;
  const afterNodes = evidence?.target_after ?? Math.max(0, verification.nodes_total - verification.nodes_resolved);

  return (
    <section aria-labelledby="verification-heading" className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <h3
            id="verification-heading"
            className="flex items-center gap-2 text-sm font-semibold text-mist-50"
          >
            {meta.icon}
            {verification.status === "error"
              ? meta.headline
              : `${verification.nodes_resolved} of ${verification.nodes_total} resolved`}
          </h3>
          <p className="text-xs leading-relaxed text-mist-400">{meta.headline}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={meta.tone}>{meta.label}</Badge>
          {evidence?.semantic_outcome ? (
            <Badge
              tone={
                evidence.semantic_outcome === "VERIFIED"
                  ? "ok"
                  : evidence.semantic_outcome === "FAILED"
                    ? "danger"
                    : "warn"
              }
            >
              {evidence.semantic_outcome === "VERIFIED"
                ? "Verified"
                : evidence.semantic_outcome === "PARTIALLY_VERIFIED"
                  ? "Partially verified"
                  : evidence.semantic_outcome === "FAILED"
                    ? "Failed semantic check"
                    : "Manual review required"}
            </Badge>
          ) : null}
          <Badge tone="muted">
            {verification.new_violations} new{" "}
            {verification.new_violations === 1 ? "issue" : "issues"}
          </Badge>
        </div>
      </div>

      {verification.notes ? (
        <p className="rounded-xl border border-white/[0.06] bg-ink-950/50 px-3 py-2 text-xs leading-relaxed text-mist-300">
          {verification.notes}
        </p>
      ) : null}

      <table className="w-full border-collapse text-left text-xs">
        <caption className="sr-only">
          Before and after counts for the targeted rule, measured by axe-core
        </caption>
        <thead>
          <tr className="text-[10px] uppercase tracking-[0.12em] text-mist-600">
            <th scope="col" className="py-1.5 pr-3 font-medium">
              Measure
            </th>
            <th scope="col" className="py-1.5 pr-3 text-right font-medium">
              Before
            </th>
            <th scope="col" className="py-1.5 text-right font-medium">
              After
            </th>
          </tr>
        </thead>
        <tbody className="text-mist-300">
          <tr className="border-t border-white/[0.06]">
            <th scope="row" className="py-1.5 pr-3 font-normal">
              <span className="font-mono text-[11px]">{verification.rule_id}</span> nodes
            </th>
            <td className="py-1.5 pr-3 text-right font-mono">{beforeNodes}</td>
            <td className="py-1.5 text-right font-mono">{afterNodes}</td>
          </tr>
          <tr className="border-t border-white/[0.06]">
            <th scope="row" className="py-1.5 pr-3 font-normal">
              Resolved
            </th>
            <td className="py-1.5 pr-3 text-right font-mono text-mist-500">—</td>
            <td className="py-1.5 text-right font-mono">{verification.nodes_resolved}</td>
          </tr>
          <tr className="border-t border-white/[0.06]">
            <th scope="row" className="py-1.5 pr-3 font-normal">
              Newly introduced
            </th>
            <td className="py-1.5 pr-3 text-right font-mono text-mist-500">—</td>
            <td className="py-1.5 text-right font-mono">{verification.new_violations}</td>
          </tr>
        </tbody>
      </table>

      {evidence?.semantic_checks?.checks &&
      Object.keys(evidence.semantic_checks.checks).length > 0 ? (
        <div className="rounded-xl border border-white/[0.06] bg-ink-950/50 px-3 py-2">
          <h3 className="text-[11px] font-semibold uppercase tracking-[0.12em] text-mist-500">
            Independent semantic checks
          </h3>
          <ul className="mt-1.5 grid gap-1 sm:grid-cols-2">
            {Object.entries(evidence.semantic_checks.checks).map(([key, passed]) => (
              <li key={key} className="flex items-start gap-1.5 text-xs text-mist-300">
                {passed ? (
                  <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ok-400" aria-hidden="true" />
                ) : (
                  <X className="mt-0.5 h-3.5 w-3.5 shrink-0 text-critical-300" aria-hidden="true" />
                )}
                <span>
                  {SEMANTIC_CHECK_LABELS[key] ?? key}
                  <span className="sr-only">{passed ? " — passed" : " — failed"}</span>
                </span>
              </li>
            ))}
          </ul>
          {evidence.semantic_checks.reasons && evidence.semantic_checks.reasons.length > 0 ? (
            <ul className="mt-2 list-disc space-y-1 pl-4 text-[11px] leading-relaxed text-mist-400">
              {evidence.semantic_checks.reasons.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {evidence && evidence.regressions.length > 0 ? (
        <div className="rounded-xl border border-critical-400/25 bg-critical-500/[0.06] px-3 py-2">
          <h3 className="text-[11px] font-semibold uppercase tracking-[0.12em] text-critical-300">
            New violations introduced by this patch
          </h3>
          <ul className="mt-1.5 space-y-1 text-xs text-mist-300">
            {evidence.regressions.map((regression) => (
              <li key={regression.rule_id}>
                <span className="font-mono text-critical-300">{regression.rule_id}</span>{" "}
                {regression.title} · {regression.nodes}{" "}
                {regression.nodes === 1 ? "node" : "nodes"}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {evidence?.before && evidence.after ? (
        <BeforeAfterPane
          beforeImage={evidence.before}
          afterImage={evidence.after}
          scanId={scanId}
          viewport={{ width: 1280, height: 800 }}
        />
      ) : null}

      <p className="text-[11px] leading-relaxed text-mist-600">
        Measured in a local reconstruction of the captured page with axe-core 4.14.1, using the
        same viewport. This is not a rescan of the live website and it does not prove conformance.
        {verification.duration_ms !== null
          ? ` Trial took ${formatDuration(verification.duration_ms)}.`
          : ""}
        {` ${formatDateTime(verification.created_at)}.`}
      </p>
    </section>
  );
}
