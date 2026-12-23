import { AlertTriangle, CheckCircle2, CircleDashed, ShieldCheck } from "lucide-react";

import type { Repair } from "@/api/types";
import { Badge, type BadgeTone } from "@/components/ui";

const DIMENSIONS: {
  key: "evidence_completeness" | "strategy_applicability" | "patch_safety" | "semantic_verification" | "browser_verification";
  label: string;
  hint: string;
}[] = [
  {
    key: "evidence_completeness",
    label: "Evidence completeness",
    hint: "Whether the captured DOM contains the facts this repair relies on.",
  },
  {
    key: "strategy_applicability",
    label: "Strategy applicability",
    hint: "Whether a safe rule-specific strategy applied, or a person must decide.",
  },
  {
    key: "patch_safety",
    label: "Patch safety",
    hint: "Whether the patch passed the validator before it was stored.",
  },
  {
    key: "semantic_verification",
    label: "Semantic verification",
    hint: "Independent checks on names, references and preserved content.",
  },
  {
    key: "browser_verification",
    label: "Browser verification",
    hint: "Real axe runs in the isolated sandbox, before and after the patch.",
  },
];

const VALUE_META: Record<string, { label: string; tone: BadgeTone }> = {
  sufficient: { label: "Sufficient", tone: "ok" },
  partial: { label: "Partial", tone: "warn" },
  insufficient: { label: "Insufficient", tone: "danger" },
  unknown: { label: "Unknown", tone: "muted" },
  applicable: { label: "Applicable", tone: "ok" },
  manual_review: { label: "Manual review", tone: "warn" },
  validated: { label: "Validated", tone: "ok" },
  pending: { label: "Pending", tone: "muted" },
  not_run: { label: "Not run", tone: "muted" },
  passed: { label: "Passed", tone: "ok" },
  failed: { label: "Failed", tone: "danger" },
};

function valueMeta(value: string | undefined) {
  return VALUE_META[value ?? ""] ?? { label: value ?? "Unknown", tone: "muted" as BadgeTone };
}

/**
 * Section E of the Repair Studio: the independent checks behind one patch.
 * These dimensions are descriptive; the stored verification result stays
 * authoritative and is shown in the verify step.
 */
export function SafetyConfidenceCard({ repair }: { repair: Repair }) {
  const semantic = repair.semantic;
  const assessment = semantic?.assessment ?? null;
  const name = semantic?.semantic_name ?? null;

  return (
    <div className="space-y-4">
      {assessment ? (
        <dl className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {DIMENSIONS.map((dimension) => {
            const value = assessment[dimension.key];
            const meta = valueMeta(value);
            const note = assessment.notes?.[dimension.key];
            return (
              <div
                key={dimension.key}
                className="rounded-xl border border-white/[0.06] bg-ink-900/50 px-3 py-2.5"
              >
                <dt className="text-[11px] font-semibold uppercase tracking-[0.12em] text-mist-500">
                  {dimension.label}
                </dt>
                <dd className="mt-1.5 flex items-center gap-2">
                  <Badge tone={meta.tone}>{meta.label}</Badge>
                </dd>
                <dd className="mt-1.5 text-[11px] leading-relaxed text-mist-500">
                  {note ?? dimension.hint}
                </dd>
              </div>
            );
          })}
        </dl>
      ) : (
        <p className="rounded-xl border border-white/[0.06] bg-ink-900/50 px-4 py-3 text-xs leading-relaxed text-mist-400">
          No evidence assessment was stored with this patch. It passed the safety
          validator before storage and is re-validated inside the sandbox before
          any trial; run the checks in the verify step for the real result.
        </p>
      )}

      {semantic && (semantic.level || semantic.reasons.length > 0) ? (
        <div className="rounded-xl border border-white/[0.06] bg-ink-900/50 px-4 py-3">
          <h3 className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-accent-300">
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
            Confidence basis
          </h3>
          {semantic.level ? (
            <p className="mt-1.5 text-xs text-mist-300">
              Level: <span className="font-medium text-mist-100">{semantic.level}</span>
              {semantic.reasons.length > 0 ? ` — ${semantic.reasons.join("; ")}` : ""}
            </p>
          ) : null}
          <p className="mt-1 text-[11px] leading-relaxed text-mist-500">
            Descriptive only. It never replaces the measured sandbox result.
          </p>
        </div>
      ) : null}

      {name && name.issues.length > 0 ? (
        <div className="rounded-xl border border-moderate-400/25 bg-moderate-400/[0.06] px-4 py-3">
          <h3 className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-moderate-300">
            <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
            Accessible-name concerns
          </h3>
          {name.name ? (
            <p className="mt-1 font-mono text-[11px] text-mist-300">name: “{name.name}”</p>
          ) : null}
          <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-mist-300">
            {name.issues.map((issue) => (
              <li key={issue}>{issue}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {semantic?.manual_review_reason ? (
        <div className="rounded-xl border border-moderate-400/25 bg-moderate-400/[0.06] px-4 py-3">
          <h3 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-moderate-300">
            Manual review advised before applying
          </h3>
          <p className="mt-1.5 text-xs leading-relaxed text-mist-300">
            {semantic.manual_review_reason}
          </p>
          {semantic.manual_review_guidance?.recommended_action ? (
            <p className="mt-1.5 text-xs leading-relaxed text-mist-400">
              <span className="font-medium text-mist-300">Recommended:</span>{" "}
              {semantic.manual_review_guidance.recommended_action}
            </p>
          ) : null}
        </div>
      ) : null}

      {repair.status === "rejected" ? (
        <p className="flex items-center gap-1.5 text-xs text-mist-500">
          <CircleDashed className="h-3.5 w-3.5" aria-hidden="true" />
          This patch was rejected and will not be offered again. Its history is kept for audit.
        </p>
      ) : (
        <p className="flex items-center gap-1.5 text-[11px] leading-relaxed text-mist-500">
          <CheckCircle2 className="h-3.5 w-3.5 text-ok-400" aria-hidden="true" />
          Nothing here marks the repair as fixed. Only the verify step can do that.
        </p>
      )}
    </div>
  );
}

