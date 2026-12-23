import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Code2,
  Eye,
  FlaskConical,
  Info,
  Languages,
  ShieldCheck,
  Sparkles,
  Wand2,
} from "lucide-react";
import { useEffect, useId, useState, type ReactNode } from "react";

import { ApiError, toApiError } from "@/api/client";
import {
  createRepair,
  fetchVerifications,
  previewRepairInSandbox,
  rejectRepair,
  verifyRepair,
} from "@/api/repairs";
import { evidenceUrl } from "@/api/scans";
import type {
  Explanation,
  IssueDetail,
  Repair,
  RepairMode,
  RepairSandboxPreview,
  RepairStatus,
  Verification,
} from "@/api/types";
import { SandboxFrame } from "@/components/verify/SandboxFrame";
import { VerificationSummary } from "@/components/verify/VerificationSummary";
import {
  Badge,
  Button,
  Card,
  Field,
  Input,
  Select,
  Skeleton,
  type BadgeTone,
} from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatDateTime, formatDuration } from "@/lib/format";
import {
  COMMON_LANGUAGES,
  LANGUAGE_TAG_CUSTOM,
  cleanLanguageTag,
  languageTagProblem,
} from "@/lib/languageTags";

import { CopyFixButton } from "./CopyFixButton";
import { DiffView } from "./DiffView";
import { ExplanationCard } from "./ExplanationCard";
import { ManualReviewPanel } from "./ManualReviewPanel";
import { SafetyConfidenceCard } from "./SafetyConfidenceCard";
import {
  RepairStepRail,
  scrollToStep,
  type StepKey,
} from "./RepairStepRail";

const STATUS_TONE: Record<RepairStatus, BadgeTone> = {
  suggested: "muted",
  verified: "ok",
  partial: "warn",
  failed: "danger",
  rejected: "danger",
};

const STATUS_LABEL: Record<RepairStatus, string> = {
  suggested: "Patch stored · not verified",
  verified: "Verified in the sandbox",
  partial: "Partially verified in the sandbox",
  failed: "Verification failed",
  rejected: "Rejected — rolled back",
};

function providerName(repair: Repair): string {
  if (repair.provider === "null") return "Offline rulebook";
  if (repair.provider === "gemini") return "Gemini";
  return repair.provider;
}

function wcagCriteria(tags: string[]): string[] {
  return tags
    .filter((tag) => /^wcag\d{3}$/.test(tag))
    .map((tag) => `${tag[4]}.${tag[5]}.${tag[6]}`);
}

function viewportRestrictions(markup: string): string[] {
  const quoted = markup.match(/\bcontent\s*=\s*(["'])(.*?)\1/i)?.[2];
  const unquoted = quoted ?? markup.match(/\bcontent\s*=\s*([^\s>]+)/i)?.[1];
  if (!unquoted) return [];
  return unquoted.split(/[,;]/).map((directive) => directive.trim()).filter((directive) => {
    const match = directive.match(/^([a-z][a-z0-9_-]*)\s*=\s*(.*?)\s*$/i);
    if (!match) return false;
    const key = match[1].toLowerCase();
    const value = match[2];
    return (key === "user-scalable" && ["no", "0"].includes(value.toLowerCase())) ||
      (key === "maximum-scale" && /^\d+(?:\.\d+)?$/.test(value) && Number(value) < 2);
  });
}

function OutcomeNotice({
  verification,
  mode,
  onRetry,
  onGenerate,
  onReview,
}: {
  verification: Verification;
  mode: RepairMode;
  onRetry: () => void;
  onGenerate: (mode: RepairMode) => void;
  onReview: () => void;
}) {
  const evidence = verification.evidence;
  const beforeNodes = evidence?.target_before ?? verification.nodes_total;
  const afterNodes =
    evidence?.target_after ?? Math.max(0, verification.nodes_total - verification.nodes_resolved);
  const failed = verification.status === "fail";
  const partial = verification.status === "partial";
  const otherMode: RepairMode = mode === "minimal" ? "recommended" : "minimal";

  const headline = failed
    ? "This repair failed the check"
    : partial
      ? "This repair is only partial"
      : "The check could not compare this patch";

  const newNodes = verification.new_violations;
  const newNodesLabel = `${newNodes} new violation${newNodes === 1 ? "" : "s"}`;

  const summary = failed
    ? `The patch was applied in the sandbox and measured. ${afterNodes} of ${beforeNodes} ${verification.rule_id} nodes still fail, so the issue is not fixed.`
    : partial
      ? afterNodes > 0
        ? `The patch resolved some nodes but not all: ${afterNodes} of ${beforeNodes} ${verification.rule_id} nodes still fail.`
        : `The finding itself is resolved, but the patch introduced ${newNodesLabel}, so this is not a clean pass.`
      : "The sandbox could not reproduce the original finding, so no honest before/after result exists. This is not a pass and not a partial fix.";

  return (
    <div
      role={failed || partial ? "alert" : "status"}
      className={cn(
        "rounded-2xl border px-4 py-4",
        failed
          ? "border-critical-400/35 bg-critical-500/[0.08]"
          : "border-moderate-400/30 bg-moderate-400/[0.07]",
      )}
    >
      <h3 className="flex items-center gap-2 text-sm font-semibold text-mist-50">
        <AlertTriangle
          className={cn(
            "h-4 w-4",
            failed ? "text-critical-300" : "text-moderate-300",
          )}
          aria-hidden="true"
        />
        {headline}
      </h3>
      <p className="mt-1 text-sm leading-relaxed text-mist-300">{summary}</p>

      {failed || partial ? (
        <div className="mt-3 rounded-xl border border-white/[0.07] bg-ink-950/40 px-3 py-2">
          <h4 className="text-[11px] font-semibold uppercase tracking-[0.12em] text-mist-500">
            {afterNodes > 0
              ? "Still failing after the patch"
              : "New violations introduced by the patch"}
          </h4>
          <ul className="mt-1.5 space-y-1 text-xs text-mist-300">
            {afterNodes > 0 ? (
              <li>
                <code className="font-mono text-critical-300">{verification.rule_id}</code>{" "}
                — {afterNodes} of {beforeNodes} node{beforeNodes === 1 ? "" : "s"} still fail
              </li>
            ) : null}
            {evidence?.regressions.map((regression) => (
              <li key={regression.rule_id}>
                <code className="font-mono text-critical-300">{regression.rule_id}</code>{" "}
                — new: {regression.nodes} node{regression.nodes === 1 ? "" : "s"} (
                {regression.title})
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <p className="mt-3 text-xs leading-relaxed text-mist-400">
        Next: generate the {otherMode} option as a new attempt, review this patch, or fix the
        element by hand. Nothing is reported as fixed until a check passes.
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button
          variant="primary"
          size="sm"
          onClick={() => onGenerate(otherMode)}
          icon={<Wand2 className="h-3.5 w-3.5" aria-hidden="true" />}
        >
          Generate the {otherMode} option
        </Button>
        <Button variant="secondary" size="sm" onClick={onReview}>
          Review the patch code
        </Button>
        <Button variant="ghost" size="sm" onClick={onRetry}>
          {failed || partial ? "Run the check again" : "Try the check again"}
        </Button>
      </div>
    </div>
  );
}

function StepSection({
  anchor,
  number,
  title,
  description,
  actions,
  children,
}: {
  anchor: string;
  number?: number;
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div
      id={`repair-step-${anchor}`}
      tabIndex={-1}
      className="al-focus scroll-mt-24"
    >
      <Card
        title={
          <span className="flex items-center gap-2">
            {number !== undefined ? (
              <span className="font-mono text-[11px] text-accent-300">
                {String(number).padStart(2, "0")}
              </span>
            ) : null}
            {title}
          </span>
        }
        description={description}
        actions={actions}
      >
        {children}
      </Card>
    </div>
  );
}

function ModeOption({
  value,
  selectedMode,
  title,
  body,
  onSelect,
}: {
  value: RepairMode;
  selectedMode: RepairMode;
  title: string;
  body: string;
  onSelect: (mode: RepairMode) => void;
}) {
  const active = value === selectedMode;
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={() => onSelect(value)}
      className={cn(
        "al-focus h-full rounded-xl border px-4 py-3 text-left transition",
        active
          ? "border-accent-400/50 bg-accent-400/[0.07]"
          : "border-white/[0.07] bg-ink-900/50 hover:border-white/20",
      )}
    >
      <span className="flex items-center justify-between gap-2">
        <span className="text-sm font-semibold text-mist-50">{title}</span>
        <span
          aria-hidden="true"
          className={cn(
            "flex h-4 w-4 items-center justify-center rounded-full border",
            active ? "border-accent-400 bg-accent-400 text-ink-950" : "border-white/20",
          )}
        >
          {active ? <Check className="h-2.5 w-2.5" /> : null}
        </span>
      </span>
      <span className="mt-1 block text-xs leading-relaxed text-mist-400">{body}</span>
    </button>
  );
}

function LanguageConfirmation({
  choice,
  custom,
  confirmed,
  problem,
  preview,
  onChoice,
  onCustom,
  onConfirm,
}: {
  choice: string;
  custom: string;
  confirmed: boolean;
  problem: string | null;
  preview: string | null;
  onChoice: (value: string) => void;
  onCustom: (value: string) => void;
  onConfirm: (value: boolean) => void;
}) {
  const selectId = useId();
  const inputId = useId();
  const usingCustom = choice === LANGUAGE_TAG_CUSTOM;
  const ready = preview !== null && problem === null;

  return (
    <div className="space-y-3 rounded-2xl border border-accent-400/25 bg-accent-400/[0.05] px-4 py-4">
      <h3 className="flex items-center gap-2 text-sm font-semibold text-mist-50">
        <Languages className="h-4 w-4 text-accent-300" aria-hidden="true" />
        Confirm the page's primary language
      </h3>
      <p className="text-xs leading-relaxed text-mist-400">
        This page does not declare a language, and the scan cannot know which one it is.
        Choose the language the page is written in, or type its BCP 47 tag. AccessLens
        never guesses it.
      </p>

      <div className="grid gap-3 sm:grid-cols-2">
        <Field
          label="Common languages"
          htmlFor={selectId}
          hint="A shortcut list. Any valid BCP 47 tag is accepted."
        >
          <Select
            id={selectId}
            value={choice}
            onChange={(event) => onChoice(event.target.value)}
          >
            <option value="">Choose the page language…</option>
            {COMMON_LANGUAGES.map((item) => (
              <option key={item.tag} value={item.tag}>
                {item.label} — {item.tag}
              </option>
            ))}
            <option value={LANGUAGE_TAG_CUSTOM}>Other language (type the tag)</option>
          </Select>
        </Field>
        <Field
          label="BCP 47 language tag"
          htmlFor={inputId}
          hint="For example pt-BR, es-419 or zh-Hant-TW."
          error={choice !== "" && problem ? problem : null}
        >
          <Input
            id={inputId}
            value={custom}
            onChange={(event) => onCustom(event.target.value)}
            placeholder="en-GB"
            autoComplete="off"
            spellCheck={false}
            disabled={!usingCustom}
          />
        </Field>
      </div>

      <label className="flex items-start gap-2 rounded-xl border border-white/[0.07] bg-ink-950/40 px-3 py-2 text-xs leading-relaxed text-mist-300">
        <input
          type="checkbox"
          checked={confirmed}
          disabled={!ready}
          onChange={(event) => onConfirm(event.target.checked)}
          className="mt-0.5 h-4 w-4 shrink-0 rounded border-white/20 bg-ink-900 accent-accent-400 disabled:opacity-50"
        />
        <span>
          I confirm this is the website's primary language.{" "}
          {preview ? (
            <>
              The patch adds{" "}
              <code className="font-mono text-accent-200">lang="{preview}"</code> to the{" "}
              <code className="font-mono">&lt;html&gt;</code> start tag and changes nothing
              else.
            </>
          ) : (
            "Choose a valid tag to enable the confirmation."
          )}
        </span>
      </label>
    </div>
  );
}

function GenerateNotice({
  error,
  hasRepair,
  helpUrl,
  onRetry,
  onOtherMode,
}: {
  error: ApiError;
  hasRepair: boolean;
  helpUrl: string | null;
  onRetry: () => void;
  onOtherMode: () => void;
}) {
  const unavailable = error.code === "AI_UNAVAILABLE";
  const invalid = error.code === "AI_INVALID_OUTPUT";
  const validation = error.code === "VALIDATION_ERROR";
  const details = error.details ?? {};
  const refusalCategory =
    typeof details.refusal_category === "string" ? details.refusal_category : null;
  const geminiRelevant =
    typeof details.gemini_relevant === "boolean" ? details.gemini_relevant : true;
  const manualReview =
    details.manual_review && typeof details.manual_review === "object"
      ? (details.manual_review as Record<string, unknown>)
      : null;
  const missingEvidenceRaw = Array.isArray(details.missing_evidence)
    ? details.missing_evidence
    : manualReview && Array.isArray(manualReview.missing_evidence)
      ? manualReview.missing_evidence
      : [];
  const missingEvidence = missingEvidenceRaw.filter(
    (item): item is string => typeof item === "string" && item.trim().length > 0,
  );
  const affectedElements =
    manualReview && Array.isArray(manualReview.affected_elements)
      ? manualReview.affected_elements.filter(
          (item): item is string => typeof item === "string" && item.trim().length > 0,
        )
      : [];
  const recommendedAction =
    manualReview && typeof manualReview.recommended_action === "string"
      ? manualReview.recommended_action
      : null;
  const manualReviewId =
    manualReview && typeof manualReview.id === "string" ? manualReview.id : null;
  const evidenceSummary =
    details.evidence_summary && typeof details.evidence_summary === "object"
      ? (details.evidence_summary as Record<string, unknown>)
      : null;
  const capturedElement =
    evidenceSummary && typeof evidenceSummary.captured_element === "string"
      ? evidenceSummary.captured_element
      : null;
  const existingLabels =
    evidenceSummary && Array.isArray(evidenceSummary.existing_associated_labels)
      ? evidenceSummary.existing_associated_labels.filter(
          (item): item is string => typeof item === "string" && item.trim().length > 0,
        )
      : [];
  const capturedPlaceholder =
    evidenceSummary && typeof evidenceSummary.placeholder === "string" && evidenceSummary.placeholder
      ? evidenceSummary.placeholder
      : null;

  const isAmbiguousLabel = unavailable && refusalCategory === "ambiguous_label";
  const isBrokenAssociation = unavailable && refusalCategory === "broken_label_association";
  const isIncompleteCapture = unavailable && refusalCategory === "incomplete_dom_capture";
  const isInsufficientEvidence = unavailable && refusalCategory === "insufficient_evidence";
  const isUnsafeAuto = unavailable && refusalCategory === "unsafe_automatic_repair";
  const isEvidenceRefusal =
    isInsufficientEvidence ||
    isUnsafeAuto ||
    isAmbiguousLabel ||
    isBrokenAssociation ||
    isIncompleteCapture;
  const isProviderUnavailable = unavailable && !isEvidenceRefusal;

  const heading = validation
    ? "The page language was not accepted"
    : isAmbiguousLabel
      ? "Ambiguous label evidence"
      : isBrokenAssociation
        ? "Broken label association"
        : isIncompleteCapture
          ? "Incomplete DOM capture"
          : isInsufficientEvidence
            ? "Repair requires more evidence"
            : isUnsafeAuto
              ? "Automatic repair is unsafe for this finding"
              : isProviderUnavailable
                ? "AI provider is currently unavailable"
                : invalid
                  ? "The generated patch was rejected"
                  : "The repair could not be generated";

  return (
    <div
      role="alert"
      className="rounded-2xl border border-moderate-400/30 bg-moderate-400/[0.07] px-4 py-4"
    >
      <div className="flex items-start gap-3">
        <AlertTriangle
          className="mt-0.5 h-4 w-4 shrink-0 text-moderate-300"
          aria-hidden="true"
        />
        <div className="min-w-0 space-y-2.5">
          <h3 className="text-sm font-semibold text-mist-50">{heading}</h3>
          <p className="text-sm leading-relaxed text-mist-300">{error.message}</p>

          {capturedElement ? (
            <div className="rounded-xl border border-white/8 bg-ink-900/50 px-3 py-2.5">
              <p className="text-[11px] font-medium uppercase tracking-wider text-mist-400">
                Captured element &amp; label evidence
              </p>
              <code className="mt-1 block overflow-x-auto rounded bg-ink-950/60 px-2 py-1 font-mono text-[11px] text-mist-200">
                {capturedElement}
              </code>
              <p className="mt-1.5 text-[11px] text-mist-400">
                Associated labels:{" "}
                <span className="text-mist-200">
                  {existingLabels.length > 0 ? existingLabels.join(", ") : "None captured"}
                </span>
                {capturedPlaceholder ? (
                  <>
                    {" · "}Placeholder:{" "}
                    <span className="text-mist-200">"{capturedPlaceholder}"</span> (not a
                    programmatic label)
                  </>
                ) : null}
              </p>
            </div>
          ) : null}

          {missingEvidence.length > 0 ? (
            <div className="rounded-xl border border-white/8 bg-ink-900/50 px-3 py-2.5">
              <p className="text-[11px] font-medium uppercase tracking-wider text-mist-400">
                Missing or blocking evidence
              </p>
              <ul className="mt-1 list-disc space-y-1 pl-4 text-xs leading-relaxed text-mist-300">
                {missingEvidence.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {affectedElements.length > 0 ? (
            <p className="text-xs leading-relaxed text-mist-400">
              <span className="font-medium text-mist-300">Affected element:</span>{" "}
              <code className="rounded bg-white/5 px-1.5 py-0.5 font-mono text-[11px] text-mist-200">
                {affectedElements.join(", ")}
              </code>
            </p>
          ) : null}

          {recommendedAction ? (
            <p className="text-xs leading-relaxed text-mist-300">
              <span className="font-medium text-mist-200">Manual remediation:</span>{" "}
              {recommendedAction}
            </p>
          ) : null}

          {invalid ? (
            <p className="text-xs leading-relaxed text-mist-500">
              Validation rejected the patch before it was stored, so nothing unsafe reached
              the sandbox. Try again, or fix the element by hand.
            </p>
          ) : null}

          <ul className="space-y-1.5 text-xs leading-relaxed text-mist-400">
            <li>
              The scan still shows the real finding. No patch was applied, and the issue
              remains open until fixed and re-scanned.
            </li>
            {isEvidenceRefusal ? (
              <li>
                {geminiRelevant
                  ? "Configuring Gemini in Settings may help for rules outside the offline rulebook."
                  : "Gemini configuration is not relevant here: the captured DOM itself lacks the evidence needed to name or safely change this element."}
              </li>
            ) : (
              <li>
                {isProviderUnavailable
                  ? "Configure Gemini in Settings or try again once the provider is available."
                  : "A second attempt may return a clean patch; the prompt and evidence are unchanged."}
              </li>
            )}
            {manualReviewId ? (
              <li className="text-mist-300">
                Recorded in Manual Review (<span className="font-mono">{manualReviewId}</span>
                ) for audit tracking and reviewer resolution below.
              </li>
            ) : null}
          </ul>

          <div className="flex flex-wrap gap-2 pt-1">
            {!isEvidenceRefusal ? (
              <Button
                variant="secondary"
                size="sm"
                onClick={onRetry}
                icon={<Wand2 className="h-3.5 w-3.5" aria-hidden="true" />}
              >
                Try again
              </Button>
            ) : null}
            {isEvidenceRefusal ? (
              <a
                href="#manual-review-panel"
                className="al-focus inline-flex h-8 items-center rounded-xl border border-emerald-400/30 bg-emerald-500/10 px-3 text-xs font-medium text-emerald-200 hover:bg-emerald-500/20"
              >
                Review in Manual Review
              </a>
            ) : null}
            {isProviderUnavailable ? (
              <Button variant="secondary" size="sm" onClick={onOtherMode}>
                {hasRepair ? "Generate the other option" : "Try the other option"}
              </Button>
            ) : null}
            {helpUrl ? (
              <a
                href={helpUrl}
                target="_blank"
                rel="noreferrer"
                className="al-focus inline-flex h-8 items-center rounded-xl border border-white/10 px-3 text-xs text-mist-300 hover:text-mist-50"
              >
                Rule documentation
              </a>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
}

interface RepairWorkspaceProps {
  issue: IssueDetail;
  explanation: Explanation | null;
  explaining: boolean;
  explainError: ApiError | null;
  notice: string | null;
  onExplain: (force: boolean) => void;
}

export function RepairWorkspace({
  issue,
  explanation,
  explaining,
  explainError,
  notice,
  onExplain,
}: RepairWorkspaceProps) {
  const historyId = useId();
  const modeGroupId = useId();
  const [repairs, setRepairs] = useState<Repair[]>(issue.repairs);
  const [selectedId, setSelectedId] = useState<string | null>(
    issue.repairs.find((repair) => repair.status !== "rejected" && repair.status !== "failed")
      ?.id ?? issue.repairs[0]?.id ?? null,
  );
  const [mode, setMode] = useState<RepairMode>("minimal");
  const [generating, setGenerating] = useState(false);
  const [generateError, setGenerateError] = useState<ApiError | null>(null);

  // html-has-lang: the page language is a fact only the user knows.
  const needsLanguage = issue.rule_id === "html-has-lang";
  const [languageChoice, setLanguageChoice] = useState("");
  const [customLanguage, setCustomLanguage] = useState("");
  const [languageConfirmed, setLanguageConfirmed] = useState(false);

  const [reviewed, setReviewed] = useState(false);
  const [preview, setPreview] = useState<RepairSandboxPreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<ApiError | null>(null);
  const [applied, setApplied] = useState(false);
  const [appliedAt, setAppliedAt] = useState<string | null>(null);

  const [verification, setVerification] = useState<Verification | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [verifyError, setVerifyError] = useState<ApiError | null>(null);

  useEffect(() => {
    setRepairs(issue.repairs);
    setSelectedId(
      issue.repairs.find((repair) => repair.status !== "rejected" && repair.status !== "failed")
        ?.id ?? issue.repairs[0]?.id ?? null,
    );
    setPreview(null);
    setAppliedAt(null);
    setVerification(null);
    setGenerateError(null);
    setPreviewError(null);
    setVerifyError(null);
    setReviewed(false);
    setApplied(false);
    setLanguageChoice("");
    setCustomLanguage("");
    setLanguageConfirmed(false);
    // Only the issue identity resets the workspace; local edits stay intact.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [issue.id]);

  useEffect(() => {
    if (!selectedId) {
      setVerification(null);
      return;
    }

    let active = true;
    const controller = new AbortController();
    setHistoryLoading(true);
    setVerification(null);
    setVerifyError(null);

    fetchVerifications(selectedId, controller.signal)
      .then((rows) => {
        if (active) setVerification(rows[0] ?? null);
      })
      .catch((cause: unknown) => {
        if (!active) return;
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setVerifyError(toApiError(cause));
      })
      .finally(() => {
        if (active) setHistoryLoading(false);
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [selectedId]);

  // An explicit choice always wins; otherwise land on the newest usable patch
  // rather than a rejected or failed attempt.
  const selected =
    repairs.find((repair) => repair.id === selectedId) ??
    repairs.find((repair) => repair.status !== "rejected" && repair.status !== "failed") ??
    repairs[0] ??
    null;
  const snippet = issue.nodes[0]?.html_snippet ?? "<p>No captured element.</p>";
  const criteria = wcagCriteria(issue.wcag_tags);

  const languageTag = needsLanguage
    ? cleanLanguageTag(
        languageChoice === LANGUAGE_TAG_CUSTOM ? customLanguage : languageChoice,
      )
    : "";
  const languageProblem = needsLanguage ? languageTagProblem(languageTag) : null;
  const languageReady =
    !needsLanguage || (languageConfirmed && languageProblem === null);

  const clearSandbox = (): void => {
    setPreview(null);
    setApplied(false);
    setAppliedAt(null);
    setVerification(null);
    setPreviewError(null);
    setVerifyError(null);
  };

  const onGenerate = async (nextMode: RepairMode = mode): Promise<void> => {
    if (generating) return;
    if (!languageReady) {
      // Never guess the language: send the user back to the confirmation field.
      scrollToStep("generate");
      return;
    }
    setGenerating(true);
    setGenerateError(null);
    setMode(nextMode);
    try {
      const created = await createRepair(
        issue.id,
        nextMode,
        needsLanguage ? languageTag : undefined,
      );
      setRepairs((current) => [
        created,
        ...current.filter((repair) => repair.id !== created.id),
      ]);
      setSelectedId(created.id);
      clearSandbox();
      setReviewed(false);
    } catch (cause) {
      setGenerateError(toApiError(cause));
      setManualReviewRefresh((n) => n + 1);
    } finally {
      setGenerating(false);
    }
  };

  const renderPreview = async (): Promise<RepairSandboxPreview | null> => {
    if (!selected || selected.status === "rejected") return null;
    setPreviewLoading(true);
    setPreviewError(null);
    try {
      const result = await previewRepairInSandbox(selected.id);
      setPreview(result);
      return result;
    } catch (cause) {
      setPreviewError(toApiError(cause));
      setPreview(null);
      return null;
    } finally {
      setPreviewLoading(false);
    }
  };

  const onPreview = (): void => {
    if (previewLoading) return;
    void renderPreview();
  };

  const onApply = async (): Promise<void> => {
    if (!selected || previewLoading) return;
    setVerification(null);
    const result = await renderPreview();
    if (result === null) {
      setApplied(false);
      return;
    }
    setApplied(true);
    setAppliedAt(new Date().toISOString());
  };

  const onReject = async (): Promise<void> => {
    if (!selected || selected.status === "rejected") return;
    try {
      const updated = await rejectRepair(selected.id);
      setRepairs((current) =>
        current.map((repair) => (repair.id === updated.id ? updated : repair)),
      );
      clearSandbox();
      setReviewed(false);
    } catch (cause) {
      setGenerateError(toApiError(cause));
    }
  };

  const onVerify = async (): Promise<void> => {
    if (!selected || verifying || selected.status === "rejected") return;
    setVerifying(true);
    setVerification(null);
    setVerifyError(null);

    try {
      const result = await verifyRepair(selected.id);
      setVerification(result);
      setRepairs((current) =>
        current.map((repair) =>
          repair.id === selected.id
            ? {
                ...repair,
                status:
                  result.status === "pass" || result.status === "partial"
                    ? "verified"
                    : "failed",
              }
            : repair,
        ),
      );
    } catch (cause) {
      setVerifyError(toApiError(cause));
    } finally {
      setVerifying(false);
    }
  };

  // A stored verification means this patch already went through preview, apply
  // and the check in an earlier session, so the rail reflects that history.
  const verifiedBefore = verification !== null;
  const done: Record<StepKey, boolean> = {
    select: true,
    understand: explanation !== null,
    generate: repairs.length > 0,
    review: repairs.length > 0 && (reviewed || verifiedBefore),
    safety: repairs.length > 0,
    preview: repairs.length > 0 && (preview !== null || verifiedBefore),
    apply: applied || verifiedBefore,
    verify: verifiedBefore,
  };
  const [manualReviewRefresh, setManualReviewRefresh] = useState(0);
  // The first missing artifact decides the step. Review, preview and apply each
  // need an explicit action, so the header never claims work the user has not seen.
  const currentStep: StepKey =
    repairs.length === 0
      ? explanation
        ? "generate"
        : "understand"
      : verifiedBefore
        ? "verify"
        : !reviewed
          ? "review"
          : preview === null
            ? "preview"
            : !applied
              ? "apply"
              : "verify";

  return (
    <div className="space-y-4">
      <div className="rounded-2xl border border-white/[0.07] bg-ink-850/80 px-5 py-4">
        <RepairStepRail
          done={done}
          current={currentStep}
          verifyOutcome={verification?.status ?? null}
        />
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-white/[0.06] pt-3">
          <Badge tone="muted">{issue.rule_id}</Badge>
          {criteria.length > 0 ? (
            <Badge tone="neutral">WCAG {criteria.join(", ")}</Badge>
          ) : null}
          {issue.principle ? <Badge tone="muted">{issue.principle}</Badge> : null}
          {selected ? (
            <Badge tone={selected.provider === "null" ? "neutral" : "accent"}>
              {providerName(selected)}
            </Badge>
          ) : null}
          {selected ? (
            <Badge tone={STATUS_TONE[selected.status]}>
              {STATUS_LABEL[selected.status]}
            </Badge>
          ) : null}
          {applied ? <Badge tone="ok">Applied in sandbox</Badge> : null}
          {verification ? (
            <Badge tone={verification.status === "pass" ? "ok" : verification.status === "partial" ? "warn" : verification.status === "fail" ? "danger" : "neutral"}>
              {verification.status === "pass"
                ? "Pass"
                : verification.status === "partial"
                  ? "Partial"
                  : verification.status === "fail"
                    ? "Fail"
                    : "Not verified"}
            </Badge>
          ) : null}
        </div>
      </div>

      {/* 2. Understand */}
      <StepSection
        anchor="understand"
        number={2}
        title="Understand the problem"
        description="What axe reported, who it affects, and why the element fails."
      >
        <div className="space-y-4">
          <dl className="grid gap-3 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-[11px] text-mist-500">Severity</dt>
              <dd className="mt-0.5 text-mist-200">
                {issue.impact.charAt(0).toUpperCase() + issue.impact.slice(1)}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-mist-500">WCAG criterion</dt>
              <dd className="mt-0.5 font-mono text-mist-200">
                {criteria.length > 0 ? criteria.join(", ") : "Not mapped"}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-mist-500">Affected nodes</dt>
              <dd className="mt-0.5 text-mist-200">
                {issue.node_count} · health cost −{issue.health_cost}
              </dd>
            </div>
          </dl>

          {issue.description ? (
            <p className="rounded-xl border border-white/[0.06] bg-ink-900/50 px-4 py-3 text-sm leading-relaxed text-mist-300">
              {issue.description}
            </p>
          ) : null}

          <ExplanationCard
            explanation={explanation}
            loading={explaining}
            error={explainError}
            notice={notice}
            onExplain={onExplain}
          />
        </div>
      </StepSection>

      <StepSection
        anchor="evidence"
        title="Affected element and evidence"
        description="Captured by the scan. Markup is shown as escaped text, never rendered on this page."
        actions={
          issue.help_url ? (
            <a
              href={issue.help_url}
              target="_blank"
              rel="noreferrer"
              className="al-focus text-xs text-accent-300 underline-offset-2 hover:underline"
            >
              Rule documentation
            </a>
          ) : null
        }
      >
        {issue.rule_id === "meta-viewport" ? (
          <div className="mb-3 rounded-xl border border-accent-400/20 bg-accent-400/[0.04] px-4 py-3 text-xs leading-relaxed">
            <h3 className="font-semibold text-mist-100">Finding: Viewport zoom is restricted.</h3>
            <p className="mt-1 text-mist-400"><strong className="text-mist-200">Why it matters:</strong> Users with low vision must be able to enlarge website content.</p>
            <p className="mt-1 text-mist-400">The captured markup below shows the actual viewport declaration. The deterministic repair removes only the restrictive zoom directive and preserves responsive settings. Gemini is not needed.</p>
          </div>
        ) : null}
        {issue.nodes.length === 0 ? (
          <p className="rounded-xl border border-white/[0.06] bg-ink-900/50 px-4 py-6 text-center text-sm text-mist-500">
            This finding was stored without per-element evidence, so no repair can be
            generated from it. Re-scan the page to capture the element.
          </p>
        ) : (
          <div className="space-y-3">
            {issue.nodes.map((node, index) => (
              <details
                key={node.id}
                open={index === 0}
                className="group rounded-xl border border-white/[0.07] bg-ink-900/50"
              >
                <summary className="al-focus cursor-pointer list-none px-4 py-3 text-xs text-mist-400">
                  <span className="font-mono text-mist-300">
                    {node.target_selectors.join(", ") || "no selector"}
                  </span>
                  <span className="ml-2 text-mist-600">
                    node {node.ordinal} of {issue.nodes.length}
                  </span>
                </summary>
                <div className="space-y-2 px-4 pb-4">
                  <pre
                    tabIndex={0}
                    aria-label={`Captured markup for node ${node.ordinal}`}
                    className="max-h-60 overflow-auto rounded-lg bg-ink-950/80 p-3 font-mono text-[11px] leading-relaxed whitespace-pre-wrap text-mist-200"
                  >
                    <code>{node.html_snippet ?? "<p>No markup captured.</p>"}</code>
                  </pre>
                  {issue.rule_id === "meta-viewport" ? (
                    <div className="rounded-lg border border-white/[0.06] bg-ink-950/50 px-3 py-2 text-[11px] leading-relaxed">
                      <p className="text-mist-400"><strong className="text-mist-200">Detected evidence:</strong>{" "}
                        {viewportRestrictions(node.html_snippet ?? "").length ? viewportRestrictions(node.html_snippet ?? "").map((directive, directiveIndex) => (
                          <code key={`${directive}-${directiveIndex}`} className="mr-1 font-mono text-critical-200">{directive}</code>
                        )) : <span className="text-mist-500">No complete restrictive directive was captured.</span>}
                      </p>
                      <p className="mt-1 text-mist-400"><strong className="text-mist-200">Proposed change:</strong>{" "}
                        {viewportRestrictions(node.html_snippet ?? "").length
                          ? `Remove ${viewportRestrictions(node.html_snippet ?? "").join(" and ")}.`
                          : "No change until the captured content can be parsed safely."}
                      </p>
                    </div>
                  ) : null}
                  {node.failure_summary ? (
                    <p className="text-xs leading-relaxed text-mist-500">
                      {node.failure_summary}
                    </p>
                  ) : null}
                  {node.screenshot_path ? (
                    <a
                      href={evidenceUrl(issue.scan_id, node.screenshot_path)}
                      target="_blank"
                      rel="noreferrer"
                      className="al-focus inline-flex items-center gap-1 text-[11px] text-accent-300 underline-offset-2 hover:underline"
                    >
                      View captured screenshot
                    </a>
                  ) : null}
                </div>
              </details>
            ))}
          </div>
        )}
      </StepSection>

      {/* 3. Generate */}
      <StepSection
        anchor="generate"
        number={3}
        title="Generate a repair"
        description="Pick one valid option, then repair this issue. The patch is validated before it is stored."
        actions={
          selected ? (
            <div className="flex flex-wrap items-center gap-2">
              {repairs.length > 1 ? (
                <>
                  <label htmlFor={historyId} className="text-[11px] text-mist-500">
                    Attempt
                  </label>
                  <Select
                    id={historyId}
                    value={selected.id}
                    onChange={(event) => {
                      setSelectedId(event.target.value);
                      clearSandbox();
                      setReviewed(false);
                    }}
                    className="h-8 w-52 text-xs"
                  >
                    {repairs.map((repair, index) => (
                      <option key={repair.id} value={repair.id}>
                        {index === 0 ? "Newest" : formatDateTime(repair.created_at)} ·{" "}
                        {repair.patch_kind}
                        {repair.status !== "suggested" ? ` · ${repair.status}` : ""}
                      </option>
                    ))}
                  </Select>
                </>
              ) : null}
            </div>
          ) : null
        }
      >
        <div className="space-y-4">
          {needsLanguage ? (
            <LanguageConfirmation
              choice={languageChoice}
              custom={customLanguage}
              confirmed={languageConfirmed}
              problem={languageProblem}
              preview={languageProblem === null ? languageTag : null}
              onChoice={(value) => {
                setLanguageChoice(value);
                setLanguageConfirmed(false);
                // A chosen language replaces a leftover custom tag.
                if (value !== LANGUAGE_TAG_CUSTOM) setCustomLanguage("");
              }}
              onCustom={(value) => {
                setCustomLanguage(value);
                setLanguageConfirmed(false);
              }}
              onConfirm={setLanguageConfirmed}
            />
          ) : null}

          <div
            role="group"
            aria-labelledby={`${modeGroupId}-label`}
            className="grid gap-2 sm:grid-cols-2"
          >
            <p id={`${modeGroupId}-label`} className="sr-only">
              Repair option
            </p>
            <ModeOption
              value="minimal"
              selectedMode={mode}
              title="Minimal"
              body="The smallest change that satisfies the rule. Best when the page must keep its current structure."
              onSelect={setMode}
            />
            <ModeOption
              value="recommended"
              selectedMode={mode}
              title="Recommended"
              body="The durable pattern: a visible label, an explicit role, or the name a person would read."
              onSelect={setMode}
            />
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <Button
              variant="primary"
              onClick={() => void onGenerate(mode)}
              disabled={generating || !languageReady}
              icon={<Wand2 className="h-4 w-4" aria-hidden="true" />}
            >
              {generating
                ? "Repairing…"
                : repairs.length === 0
                  ? "Repair this issue"
                  : `Generate the ${mode} option`}
            </Button>
            <p className="text-[11px] text-mist-500">
              {needsLanguage && !languageReady
                ? "Confirm the page's primary language above, then repair this issue."
                : "The offline rulebook needs no key and makes no network call for the rules it supports. Gemini is used only when it is configured."}
            </p>
          </div>

          {generating ? (
            <div className="space-y-2" role="status" aria-live="polite">
              <p className="text-xs text-accent-200">
                Reading the captured element and building a validated patch…
              </p>
              <Skeleton className="h-4 w-3/4" />
              <Skeleton className="h-20 rounded-xl" />
            </div>
          ) : null}

          {generateError && !generating ? (
            <GenerateNotice
              error={generateError}
              hasRepair={repairs.length > 0}
              helpUrl={issue.help_url}
              onRetry={() => void onGenerate(mode)}
              onOtherMode={() =>
                void onGenerate(mode === "minimal" ? "recommended" : "minimal")
              }
            />
          ) : null}

          {!generating && repairs.length === 0 && !generateError ? (
            <p className="rounded-xl border border-white/[0.06] bg-ink-900/50 px-4 py-3 text-xs leading-relaxed text-mist-500">
              No patch exists for this finding yet. Choose an option and select{" "}
              <span className="text-mist-300">Repair this issue</span>. If the rule is not
              supported offline, the studio says so and offers the alternatives.
            </p>
          ) : null}
        </div>
      </StepSection>

      {selected ? (
        <>
          {/* 4. Review */}
          <StepSection
            anchor="review"
            number={4}
            title="Review the code"
            description="Compare the captured element with the proposed patch. The diff uses text markers, so it is readable without colour."
            actions={
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="muted">{selected.patch_kind}</Badge>
                <Badge tone="muted">{selected.language.toUpperCase()}</Badge>
                <CopyFixButton code={selected.code_after} />
              </div>
            }
          >
            <div className="space-y-4">
              <div className="grid gap-3 lg:grid-cols-2">
                <figure className="min-w-0">
                  <figcaption className="mb-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-critical-300">
                    Original
                  </figcaption>
                  <pre
                    tabIndex={0}
                    className="max-h-56 overflow-auto rounded-xl border border-critical-400/20 bg-critical-500/[0.05] p-3 font-mono text-[11px] leading-relaxed whitespace-pre-wrap text-mist-300"
                  >
                    <code>{selected.code_before || snippet}</code>
                  </pre>
                </figure>
                <figure className="min-w-0">
                  <figcaption className="mb-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-ok-400">
                    Modified
                  </figcaption>
                  <pre
                    tabIndex={0}
                    className="max-h-56 overflow-auto rounded-xl border border-ok-400/25 bg-ok-400/[0.05] p-3 font-mono text-[11px] leading-relaxed whitespace-pre-wrap text-mist-200"
                  >
                    <code>{selected.code_after}</code>
                  </pre>
                </figure>
              </div>

              <div>
                <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-mist-500">
                  Unified diff
                </h3>
                <DiffView diff={selected.diff} />
              </div>

              <div className="grid gap-3 md:grid-cols-2">
                <div className="rounded-xl border border-white/[0.06] bg-ink-900/50 px-4 py-3">
                  <h3 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-accent-300">
                    Why this works
                  </h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-mist-300">
                    {selected.rationale ?? "No rationale was stored with this patch."}
                  </p>
                  {selected.wcag_refs.length > 0 ? (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {selected.wcag_refs.map((ref) => (
                        <Badge key={ref} tone="muted" className="font-mono">
                          SC {ref}
                        </Badge>
                      ))}
                    </div>
                  ) : null}
                </div>
                <div className="rounded-xl border border-white/[0.06] bg-ink-900/50 px-4 py-3">
                  <h3 className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-moderate-300">
                    <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                    Caveats
                  </h3>
                  <ul className="mt-1.5 space-y-1.5 text-xs leading-relaxed text-mist-400">
                    {selected.caveats.length > 0 ? (
                      selected.caveats.map((caveat) => (
                        <li key={caveat} className="flex gap-1.5">
                          <span aria-hidden="true" className="text-moderate-300">
                            !
                          </span>
                          <span>{caveat}</span>
                        </li>
                      ))
                    ) : (
                      <li>No caveats were recorded for this patch.</li>
                    )}
                  </ul>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.06] pt-3">
                <p className="text-[11px] text-mist-600">
                  Generated guidance, not a conformance claim. {formatDateTime(selected.created_at)}
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  {selected.status !== "rejected" ? (
                    <Button variant="ghost" size="sm" onClick={() => void onReject()}>
                      Reject this patch
                    </Button>
                  ) : null}
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => {
                      setReviewed(true);
                      scrollToStep("preview");
                    }}
                    icon={<Eye className="h-3.5 w-3.5" aria-hidden="true" />}
                  >
                    Next: preview the change
                  </Button>
                </div>
              </div>
            </div>
          </StepSection>

          {/* 5. Safety and confidence */}
          <StepSection
            anchor="safety"
            number={5}
            title="Safety and confidence"
            description="The independent checks behind this patch. Descriptive only — the verify step produces the authoritative result."
          >
            <SafetyConfidenceCard repair={selected} />
          </StepSection>

          {/* 6. Preview */}
          <StepSection
            anchor="preview"
            number={6}
            title="Preview the repair"
            description="The captured page with the patch applied, rendered by Chromium in the isolated sandbox. No scripts, no network."
            actions={
              preview ? (
                !preview.patch_applied ? (
                  <Badge tone="warn">Patch not applied</Badge>
                ) : preview.dom_comparison.total_changes > 0 ? (
                  <Badge tone="ok">Preview rendered · DOM change verified</Badge>
                ) : (
                  <Badge tone="warn">Rendered · no DOM change detected</Badge>
                )
              ) : null
            }
          >
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <Button
                  variant={preview ? "secondary" : "primary"}
                  onClick={onPreview}
                  disabled={previewLoading || selected.status === "rejected"}
                  icon={<Eye className="h-4 w-4" aria-hidden="true" />}
                >
                  {previewLoading
                    ? "Rendering preview…"
                    : preview
                      ? "Reload preview"
                      : "Preview in sandbox"}
                </Button>
                <p className="flex items-start gap-1.5 text-[11px] leading-relaxed text-mist-500">
                  <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent-300" aria-hidden="true" />
                  The patch is rendered into a local copy of the stored page. This preview is
                  not a measurement; the check comes after the apply step.
                </p>
              </div>

              {previewLoading ? (
                <div className="space-y-2" role="status" aria-live="polite">
                  <p className="text-xs text-accent-200">
                    Rebuilding the captured page and applying the patch…
                  </p>
                  <Skeleton className="h-64 rounded-xl" />
                </div>
              ) : null}

              {previewError && !previewLoading ? (
                <div
                  role="alert"
                  className="rounded-2xl border border-critical-400/25 bg-critical-500/[0.07] px-4 py-4"
                >
                  <h3 className="text-sm font-semibold text-mist-50">
                    The patch could not be previewed in the sandbox
                  </h3>
                  <p className="mt-1 text-sm leading-relaxed text-mist-300">
                    {previewError.message}
                  </p>
                  <p className="mt-2 text-xs leading-relaxed text-mist-500">
                    Nothing changed anywhere. You can retry, generate the other option, or fix
                    the element by hand.
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Button variant="secondary" size="sm" onClick={onPreview}>
                      Try the preview again
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() =>
                        void onGenerate(mode === "minimal" ? "recommended" : "minimal")
                      }
                    >
                      Generate the other option
                    </Button>
                  </div>
                </div>
              ) : null}

              {preview && !previewLoading ? (
                <div className="space-y-3">
                  <div className="grid gap-3 lg:grid-cols-2">
                    <figure className="min-w-0 space-y-1.5">
                      <figcaption className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-critical-300">
                        <span aria-hidden="true" className="h-2 w-2 rounded-full bg-critical-400" />
                        Before · captured page
                      </figcaption>
                      <SandboxFrame
                        html={preview.before_html}
                        title="Captured page before the patch"
                        className="h-72"
                        eager
                      />
                    </figure>
                    <figure className="min-w-0 space-y-1.5">
                      <figcaption className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-ok-400">
                        <span aria-hidden="true" className="h-2 w-2 rounded-full bg-ok-400" />
                        After · patch applied
                      </figcaption>
                      <SandboxFrame
                        html={preview.after_html}
                        title="Captured page after the patch"
                        className="h-72"
                        eager
                      />
                    </figure>
                  </div>
                  {!preview.visual_change_expected && preview.dom_comparison.total_changes > 0 ? (
                    <p className="rounded-xl border border-accent-400/20 bg-accent-400/[0.04] px-3 py-2 text-[11px] leading-relaxed text-mist-300">
                      <Info className="mr-1 inline h-3.5 w-3.5 text-accent-300" aria-hidden="true" />
                      This patch changes accessibility semantics (an attribute or ARIA value) but
                      not the rendered appearance, so the Before and After panels look identical on
                      purpose. The exact change is in the DOM comparison below.
                    </p>
                  ) : null}
                  <dl className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-mist-500">
                    <div className="flex gap-1">
                      <dt>Patch kind:</dt>
                      <dd className="font-mono text-mist-300">{preview.patch_kind}</dd>
                    </div>
                    <div className="flex gap-1">
                      <dt>Target:</dt>
                      <dd className="font-mono text-mist-300">
                        {preview.selector ?? "whole document"}
                      </dd>
                    </div>
                    <div className="flex gap-1">
                      <dt>Documents:</dt>
                      <dd className="text-mist-300">
                        {(preview.before_bytes / 1024).toFixed(1)} kB →{" "}
                        {(preview.after_bytes / 1024).toFixed(1)} kB
                      </dd>
                    </div>
                    <div className="flex gap-1">
                      <dt>Patch application:</dt>
                      <dd className="text-mist-300">
                        {preview.patch_applied ? "applied in the sandbox" : "not applied"}
                      </dd>
                    </div>
                  </dl>
                  <DomComparisonPanel preview={preview} />
                  <PreviewEvidence preview={preview} />
                  <p className="text-[11px] leading-relaxed text-mist-600">{preview.notes}</p>
                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.06] pt-3">
                    <p className="text-[11px] text-mist-500">
                      Seen the change? Apply the same patch in a fresh sandbox copy next.
                    </p>
                    <Button
                      variant="primary"
                      size="sm"
                      onClick={() => scrollToStep("apply")}
                      icon={<Code2 className="h-3.5 w-3.5" aria-hidden="true" />}
                    >
                      Next: apply in sandbox
                    </Button>
                  </div>
                </div>
              ) : null}
            </div>
          </StepSection>

          {/* 7. Apply */}
          <StepSection
            anchor="apply"
            number={7}
            title="Apply the patch to the sandbox"
            description="The explicit apply step. It rebuilds the captured page in Chromium, applies the validated patch, and blocks every network request."
            actions={
              applied ? (
                <Badge tone="ok">Applied in the sandbox copy</Badge>
              ) : (
                <Badge tone="muted">Not applied yet</Badge>
              )
            }
          >
            <div className="space-y-4">
              <p className="rounded-xl border border-white/[0.06] bg-ink-900/50 px-4 py-3 text-xs leading-relaxed text-mist-400">
                <ShieldCheck
                  className="mr-1 inline h-3.5 w-3.5 text-accent-300"
                  aria-hidden="true"
                />
                The live website is never modified. The patch changes a local copy only, and
                every non-<code className="font-mono">data:</code> request is aborted.
              </p>

              <div className="flex flex-wrap items-center gap-3">
                <Button
                  variant={applied ? "secondary" : "primary"}
                  onClick={() => void onApply()}
                  disabled={previewLoading || selected.status === "rejected"}
                  icon={<Code2 className="h-4 w-4" aria-hidden="true" />}
                >
                  {previewLoading
                    ? "Applying in sandbox…"
                    : applied
                      ? "Apply again"
                      : "Apply patch in sandbox"}
                </Button>
                {applied ? (
                  <Button variant="ghost" size="sm" onClick={clearSandbox}>
                    Clear sandbox result
                  </Button>
                ) : null}
                {!preview && !previewLoading ? (
                  <p className="text-[11px] leading-relaxed text-mist-500">
                    Applies the patch to a fresh local copy. You can preview the pages first,
                    or apply now and preview afterwards.
                  </p>
                ) : null}
                {selected.patch_kind === "markup" && selected.language === "html" ? (
                  <p className="text-[11px] text-mist-600">
                    Applies to the first captured element and keeps the rest of the page.
                  </p>
                ) : null}
              </div>

              {previewLoading ? (
                <div className="space-y-2" role="status" aria-live="polite">
                  <p className="text-xs text-accent-200">
                    Rendering the captured page and applying the patch…
                  </p>
                  <Skeleton className="h-56 rounded-xl" />
                </div>
              ) : null}

              {previewError && !previewLoading ? (
                <div
                  role="alert"
                  className="rounded-2xl border border-critical-400/25 bg-critical-500/[0.07] px-4 py-4"
                >
                  <h3 className="text-sm font-semibold text-mist-50">
                    The patch could not be applied in the sandbox
                  </h3>
                  <p className="mt-1 text-sm leading-relaxed text-mist-300">
                    {previewError.message}
                  </p>
                  <p className="mt-2 text-xs leading-relaxed text-mist-500">
                    Nothing changed anywhere. You can retry, generate the other option, or fix
                    the element by hand.
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Button variant="secondary" size="sm" onClick={() => void onApply()}>
                      Try applying again
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() =>
                        void onGenerate(mode === "minimal" ? "recommended" : "minimal")
                      }
                    >
                      Generate the other option
                    </Button>
                  </div>
                </div>
              ) : null}

              {applied && preview && !previewLoading ? (
                <div className="space-y-3">
                  <div className="rounded-xl border border-ok-400/25 bg-ok-400/[0.05] px-4 py-3">
                    <h3 className="flex items-center gap-2 text-sm font-semibold text-mist-50">
                      <Check className="h-4 w-4 text-ok-400" aria-hidden="true" />
                      Patch applied in the sandbox copy
                    </h3>
                    <p className="mt-1 text-xs leading-relaxed text-mist-400">
                      A fresh local copy was rebuilt and the validated patch was applied to it.
                      The stored website is unchanged.
                    </p>
                    <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-mist-500">
                      <div className="flex gap-1">
                        <dt>Target:</dt>
                        <dd className="font-mono text-mist-300">
                          {preview.selector ?? "whole document"}
                        </dd>
                      </div>
                      <div className="flex gap-1">
                        <dt>Applied:</dt>
                        <dd className="text-mist-300">{formatDateTime(appliedAt)}</dd>
                      </div>
                    </dl>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.06] pt-3">
                    <Button variant="ghost" size="sm" onClick={() => scrollToStep("preview")}>
                      View the rendered pages
                    </Button>
                    <Button
                      variant="primary"
                      size="sm"
                      onClick={() => scrollToStep("verify")}
                      icon={<FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />}
                    >
                      Next: verify the result
                    </Button>
                  </div>
                </div>
              ) : null}
            </div>
          </StepSection>

          {/* 8. Verify */}
          <StepSection
            anchor="verify"
            number={8}
            title="Verify with real accessibility checks"
            description="Two axe-core runs: the captured page, then the same page with the patch. The result comes from those runs only."
            actions={
              verification ? (
                <Badge
                  tone={
                    verification.status === "pass"
                      ? "ok"
                      : verification.status === "partial"
                        ? "warn"
                        : verification.status === "fail"
                          ? "danger"
                          : "neutral"
                  }
                >
                  {verification.status === "pass"
                    ? "Pass"
                    : verification.status === "partial"
                      ? "Partial"
                      : verification.status === "fail"
                        ? "Fail"
                        : "Not verified"}
                </Badge>
              ) : null
            }
          >
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-3">
                <Button
                  variant="primary"
                  onClick={() => void onVerify()}
                  disabled={verifying || historyLoading || selected.status === "rejected"}
                  icon={<FlaskConical className="h-4 w-4" aria-hidden="true" />}
                >
                  {verifying
                    ? "Running checks…"
                    : verification
                      ? "Run the check again"
                      : "Run accessibility checks"}
                </Button>
                {!applied ? (
                  <p className="text-[11px] leading-relaxed text-mist-500">
                    You can verify without applying the patch: the check re-applies it in a
                    fresh sandbox.
                  </p>
                ) : (
                  <p className="text-[11px] text-mist-500">
                    axe 4.14.1 · same viewport · no network
                  </p>
                )}
              </div>

              {verifying ? (
                <div
                  role="status"
                  aria-live="polite"
                  className="space-y-2 rounded-xl border border-accent-400/20 bg-accent-400/[0.04] px-3 py-2"
                >
                  <p className="text-xs text-accent-200">
                    Rendering the original and patched documents, then running axe on both…
                  </p>
                  <Skeleton className="h-3 w-2/3" />
                  <Skeleton className="h-3 w-1/2" />
                </div>
              ) : null}

              {verifyError ? (
                <div
                  role="alert"
                  className="rounded-2xl border border-critical-400/25 bg-critical-500/[0.07] px-4 py-4"
                >
                  <h3 className="text-sm font-semibold text-mist-50">
                    The accessibility check did not finish
                  </h3>
                  <p className="mt-1 text-sm leading-relaxed text-mist-300">
                    {verifyError.message}
                  </p>
                  <p className="mt-2 text-xs text-mist-500">
                    No result was stored, so nothing is reported as fixed.
                  </p>
                  <Button
                    className="mt-3"
                    variant="secondary"
                    size="sm"
                    onClick={() => void onVerify()}
                  >
                    Try the check again
                  </Button>
                </div>
              ) : null}

              {historyLoading ? <Skeleton className="h-40 rounded-xl" /> : null}

              {!historyLoading && verification && !verifying && verification.status !== "pass" ? (
                <OutcomeNotice
                  verification={verification}
                  mode={mode}
                  onRetry={() => void onVerify()}
                  onGenerate={(next) => void onGenerate(next)}
                  onReview={() => scrollToStep("review")}
                />
              ) : null}

              {!historyLoading && verification && !verifying ? (
                <VerificationSummary verification={verification} scanId={issue.scan.id} />
              ) : null}

              {!historyLoading && !verification && !verifying && !verifyError ? (
                <div className="rounded-xl border border-dashed border-white/10 px-4 py-6 text-center">
                  <CheckCircle2
                    className="mx-auto h-5 w-5 text-mist-500"
                    aria-hidden="true"
                  />
                  <p className="mt-2 text-sm text-mist-300">
                    No check has run for this patch yet.
                  </p>
                  <p className="mt-1 text-xs text-mist-500">
                    The result shows how many target nodes were resolved and whether the patch
                    introduced any new violation.
                  </p>
                </div>
              ) : null}

              {verification && verification.duration_ms !== null ? (
                <p className="text-[11px] text-mist-600">
                  Last check took {formatDuration(verification.duration_ms)} ·{" "}
                  {formatDateTime(verification.created_at)}
                </p>
              ) : null}
            </div>
          </StepSection>
        </>
      ) : null}

      <div id="manual-review-panel">
        <ManualReviewPanel issueId={issue.id} refreshToken={manualReviewRefresh} />
      </div>
    </div>
  );
}

function formatAttributeValue(value: string | null): string {
  if (value === null) return "(absent)";
  if (value === "") return '""';
  return value;
}

/**
 * The exact structural change the patch made inside the sandbox.
 *
 * A patch can fix accessibility semantics without changing a single rendered
 * pixel (a `lang` or `aria-*` attribute), so this panel is what proves the
 * preview is real rather than two identical screenshots.
 */
function DomComparisonPanel({ preview }: { preview: RepairSandboxPreview }): ReactNode {
  const diff = preview.dom_comparison;
  const hasChanges = diff.total_changes > 0;
  return (
    <div className="rounded-2xl border border-white/[0.07] bg-ink-900/40 px-4 py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-xs font-semibold text-mist-100">
          <Code2 className="h-3.5 w-3.5 text-accent-300" aria-hidden="true" />
          DOM comparison · what the patch actually changed
        </h3>
        <Badge tone={hasChanges ? "ok" : "warn"}>
          {diff.total_changes} change{diff.total_changes === 1 ? "" : "s"}
        </Badge>
      </div>

      {!hasChanges ? (
        <p className="mt-2 text-[11px] leading-relaxed text-moderate-300">
          The sandbox found no difference between the before and after documents. The patch did not
          alter this captured page, so treat this preview as inconclusive rather than a fix.
        </p>
      ) : (
        <div className="mt-3 space-y-2">
          {diff.changed_nodes.map((node) => (
            <div
              key={`changed-${node.path}`}
              className="rounded-xl border border-white/[0.06] bg-ink-950/40 px-3 py-2"
            >
              <p className="font-mono text-[11px] text-mist-300">
                &lt;{node.tag}&gt; <span className="text-mist-600">{node.path}</span>
              </p>
              <ul className="mt-1 space-y-0.5">
                {node.attributes.map((attribute) => (
                  <li
                    key={`${node.path}-${attribute.name}`}
                    className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]"
                  >
                    <span className="text-accent-200">{attribute.name}</span>
                    <span className="text-critical-300">
                      {formatAttributeValue(attribute.before)}
                    </span>
                    <span className="text-mist-600" aria-hidden="true">
                      →
                    </span>
                    <span className="text-ok-400">{formatAttributeValue(attribute.after)}</span>
                  </li>
                ))}
                {node.text_before !== node.text_after ? (
                  <li className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
                    <span className="text-accent-200">text</span>
                    <span className="text-critical-300">{node.text_before || "(empty)"}</span>
                    <span className="text-mist-600" aria-hidden="true">
                      →
                    </span>
                    <span className="text-ok-400">{node.text_after || "(empty)"}</span>
                  </li>
                ) : null}
              </ul>
            </div>
          ))}
          {diff.added_nodes.map((node) => (
            <div
              key={`added-${node.path}`}
              className="rounded-xl border border-ok-400/20 bg-ok-400/[0.05] px-3 py-2"
            >
              <p className="font-mono text-[11px] text-ok-400">
                + &lt;{node.tag}&gt; <span className="text-mist-600">{node.path}</span>
              </p>
              {node.text_after ? (
                <p className="mt-0.5 truncate font-mono text-[11px] text-mist-400">
                  {node.text_after}
                </p>
              ) : null}
            </div>
          ))}
          {diff.removed_nodes.map((node) => (
            <div
              key={`removed-${node.path}`}
              className="rounded-xl border border-critical-400/20 bg-critical-500/[0.05] px-3 py-2"
            >
              <p className="font-mono text-[11px] text-critical-300">
                − &lt;{node.tag}&gt; <span className="text-mist-600">{node.path}</span>
              </p>
              {node.text_before ? (
                <p className="mt-0.5 truncate font-mono text-[11px] text-mist-400">
                  {node.text_before}
                </p>
              ) : null}
            </div>
          ))}
          {diff.truncated ? (
            <p className="text-[11px] text-mist-600">
              Showing the first{" "}
              {diff.changed_nodes.length + diff.added_nodes.length + diff.removed_nodes.length} of{" "}
              {diff.total_changes} changes.
            </p>
          ) : null}
        </div>
      )}
    </div>
  );
}

/**
 * Provenance for the preview, so the rendered pages can be checked rather than
 * trusted: the ids, the browser build and a hash of each document.
 */
function PreviewEvidence({ preview }: { preview: RepairSandboxPreview }): ReactNode {
  const rows: Array<[string, string]> = [
    ["Scan ID", preview.scan_id],
    ["Repair ID", preview.repair_id],
    ["Patch ID", preview.patch_id],
    ["Browser", preview.browser_version ?? "unknown"],
    ["Rendered", formatDateTime(preview.preview_at)],
    ["Patch applied", preview.patch_applied ? "yes" : "no"],
    ["Original hash", `sha256:${preview.before_hash.slice(0, 16)}…`],
    ["Modified hash", `sha256:${preview.after_hash.slice(0, 16)}…`],
  ];
  return (
    <div className="rounded-2xl border border-white/[0.07] bg-ink-950/40 px-4 py-3">
      <h3 className="flex items-center gap-2 text-xs font-semibold text-mist-100">
        <ShieldCheck className="h-3.5 w-3.5 text-accent-300" aria-hidden="true" />
        Preview provenance
      </h3>
      <dl className="mt-2 grid gap-x-4 gap-y-1 text-[11px] sm:grid-cols-2">
        {rows.map(([label, value]) => (
          <div
            key={label}
            className="flex justify-between gap-2 border-b border-white/[0.04] py-0.5"
          >
            <dt className="shrink-0 text-mist-500">{label}</dt>
            <dd className="truncate font-mono text-mist-300" title={value}>
              {value}
            </dd>
          </div>
        ))}
      </dl>
      <p className="mt-2 text-[11px] leading-relaxed text-mist-600">
        The hashes are of the two documents this sandbox run produced. Re-running the preview with an
        unchanged patch reproduces them; a different hash means the patch or the captured page changed.
      </p>
    </div>
  );
}
