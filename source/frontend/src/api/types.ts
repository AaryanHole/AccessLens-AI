/** Wire types for the API. Snake_case mirrors the server exactly. */

export type BrowserState = "running" | "stopped" | "error" | "disabled";

export interface Health {
  status: "ok" | "degraded";
  version: string;
  environment: string;
  uptime_s: number;
  db: "ok" | "error";
  db_error: string | null;
  browser: { status: BrowserState; error: string | null };
  provider: string;
  axe_version: string;
  axe_vendored: boolean;
  arbitrary_url_scans: boolean;
}

export interface Meta {
  name: string;
  version: string;
  api_base: string;
  axe_version: string;
  axe_vendored: boolean;
  scoring_version: string;
  active_provider: string;
  providers: string[];
  limits: {
    scan_timeout_s: number;
    max_pages: number;
    concurrency: number;
    queue_max: number;
    viewport: { width: number; height: number };
  };
  features: {
    arbitrary_url_scans: boolean;
    demo_scans: boolean;
    explanations: boolean;
    repairs: boolean;
    verification: boolean;
  };
  disclaimer: string;
}

export interface ApiErrorPayload {
  error: {
    code: string;
    message: string;
    details: Record<string, unknown>;
    request_id: string;
  };
}

export type ScanStatus = "queued" | "running" | "completed" | "failed" | "cancelled";
export type Impact = "critical" | "serious" | "moderate" | "minor";

export interface ScanCounts {
  critical: number;
  serious: number;
  moderate: number;
  minor: number;
  total: number;
}

export interface Scan {
  id: string;
  status: ScanStatus;
  stage: string | null;
  target_type: "url" | "demo";
  target_input: string;
  requested_url: string | null;
  final_url: string | null;
  demo_slug: string | null;
  page_title: string | null;
  http_status: number | null;
  wcag_level: string;
  ruleset: string;
  viewport: { width: number; height: number };
  axe_version: string | null;
  app_version: string | null;
  score: number | null;
  counts: ScanCounts;
  page_count: number;
  duration_ms: number | null;
  error: { code: string; message: string } | null;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface ScanListItem {
  id: string;
  status: ScanStatus;
  target_type: "url" | "demo";
  target_input: string;
  page_title: string | null;
  score: number | null;
  counts: ScanCounts;
  duration_ms: number | null;
  created_at: string;
  finished_at: string | null;
}

export interface IssueNode {
  id: string;
  ordinal: number;
  target_selectors: string[];
  xpath: string | null;
  html_snippet: string | null;
  failure_summary: string | null;
  bbox: Record<string, number> | null;
  screenshot_path: string | null;
  is_hidden: boolean;
}

export interface Issue {
  id: string;
  scan_id: string;
  page_id: string;
  rule_id: string;
  impact: Impact;
  principle: string | null;
  title: string;
  description: string | null;
  help_url: string | null;
  wcag_tags: string[];
  node_count: number;
  health_cost: number;
  fingerprint: string;
  nodes: IssueNode[];
}

export interface ScanEvent {
  id: number;
  ts: string;
  level: string;
  stage: string | null;
  message: string;
}

export interface Paged<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface ScanCreate {
  url?: string;
  demo_slug?: string;
  wcag_level?: "A" | "AA" | "AAA";
  viewport?: { width: number; height: number };
  max_pages?: number;
  include_best_practices?: boolean;
}

export type ExplainProvider = "null" | "gemini";

export interface Explanation {
  id: string;
  issue_id: string;
  provider: string;
  model: string | null;
  summary: string;
  who_affected: string | null;
  what_happens: string | null;
  why_matters: string | null;
  manual_test: string | null;
  latency_ms: number | null;
  tokens_in: number | null;
  tokens_out: number | null;
  created_at: string;
  cached: boolean;
}

export interface IssueScanContext {
  id: string;
  target_type: "url" | "demo";
  target_input: string;
  page_title: string | null;
  final_url: string | null;
  score: number | null;
  wcag_level: string;
}

export type RepairMode = "minimal" | "recommended";
export type RepairStatus = "suggested" | "verified" | "partial" | "failed" | "rejected";

export interface ManualReviewGuidance {
  rule_id: string;
  target: string;
  reason: string;
  refusal_reason: string;
  missing_evidence: string[];
  affected_elements: string[];
  recommended_action: string;
  verification_steps: string[];
}

export interface SemanticNameRead {
  name: string | null;
  is_generic: boolean;
  is_duplicated: boolean;
  is_misleading: boolean;
  is_contextually_incorrect: boolean;
  issues: string[];
}

/** The five independent repair checks. Never a combined AI score. */
export interface RepairAssessment {
  evidence_completeness: string;
  strategy_applicability: string;
  patch_safety: string;
  semantic_verification: string;
  browser_verification: string;
  notes: Record<string, string>;
}

export interface RepairSemantic {
  level: string | null;
  reasons: string[];
  semantic_name: SemanticNameRead | null;
  manual_review_reason: string | null;
  manual_review_guidance: ManualReviewGuidance | null;
  assessment: RepairAssessment | null;
}

/** One stored patch attempt for an issue. */
export interface Repair {
  id: string;
  issue_id: string;
  provider: string;
  model: string | null;
  patch_kind: string;
  language: string;
  code_before: string | null;
  code_after: string;
  diff: string | null;
  rationale: string | null;
  caveats: string[];
  wcag_refs: string[];
  status: RepairStatus;
  created_at: string;
  semantic: RepairSemantic | null;
}

/** One attribute that differs between the before and after documents. */
export interface DomAttributeChange {
  name: string;
  before: string | null;
  after: string | null;
}

/** One node in the DOM comparison (changed, added or removed). */
export interface DomNodeChange {
  path: string;
  tag: string;
  attributes: DomAttributeChange[];
  text_before: string;
  text_after: string;
}

/** The exact structural difference between the previewed documents. */
export interface DomComparison {
  changed_nodes: DomNodeChange[];
  added_nodes: DomNodeChange[];
  removed_nodes: DomNodeChange[];
  total_changes: number;
  truncated: boolean;
}

/** The patched page as the isolated sandbox renders it. Not a verification. */
export interface RepairSandboxPreview {
  repair_id: string;
  issue_id: string;
  rule_id: string;
  patch_id: string;
  scan_id: string;
  patch_kind: string;
  language: string;
  selector: string | null;
  before_html: string;
  after_html: string;
  before_bytes: number;
  after_bytes: number;
  before_hash: string;
  after_hash: string;
  browser_version: string | null;
  preview_at: string;
  patch_applied: boolean;
  document_changed: boolean;
  visual_change_expected: boolean;
  dom_comparison: DomComparison;
  notes: string;
}

export type VerificationStatus = "pass" | "partial" | "fail" | "error";

export interface Regression {
  rule_id: string;
  title: string;
  nodes: number;
}

export interface VerificationEvidence {
  before: string | null;
  after: string | null;
  regressions: Regression[];
  target_before: number;
  target_after: number;
  semantic_outcome?: string | null;
  semantic_checks?: {
    outcome?: string;
    checks?: Record<string, boolean>;
    reasons?: string[];
    warnings?: string[];
    preservation_ok?: boolean;
    broken_references?: string[];
    keyboard_issues?: string[];
  } | null;
}

/** A real before/after axe trial in the offline sandbox. */
export interface Verification {
  id: string;
  repair_id: string;
  status: VerificationStatus;
  rule_id: string;
  violations_before: number;
  violations_after: number;
  new_violations: number;
  nodes_total: number;
  nodes_resolved: number;
  notes: string | null;
  duration_ms: number | null;
  evidence: VerificationEvidence | null;
  created_at: string;
}

export type DemoVariant = "broken" | "accessible";

export interface DemoKeyboard {
  expects_trap: boolean;
  hint: string;
}

export interface DemoScanOptions {
  include_best_practices: boolean;
}

/** One teaching fixture from the bundled manifest. */
export interface Demo {
  slug: string;
  title: string;
  summary: string;
  lesson: string;
  rule: string;
  difficulty: string;
  order: number;
  expected_rules: string[];
  accessible_slug: string | null;
  accessible_expected_rules: string[];
  manual_only: boolean;
  keyboard: DemoKeyboard;
  scan_options: DemoScanOptions;
}

export interface DemoCatalog {
  items: Demo[];
  total: number;
  axe_version: string;
  note: string;
}

/** One issue plus scan context, stored explanation and repair history. */
export interface SeverityCounts {
  critical: number;
  serious: number;
  moderate: number;
  minor: number;
}

export interface TopRule {
  rule_id: string;
  title: string;
  count: number;
  nodes: number;
  impact: string | null;
  principle: string | null;
  trend: "up" | "down" | "flat" | null;
}

export interface TopPrinciple {
  principle: string;
  count: number;
}

export interface AnalyticsOverview {
  days: number;
  scans: number;
  completed: number;
  failed: number;
  avg_score: number | null;
  score_delta: number | null;
  resolved_issues: number;
  issues_by_severity: SeverityCounts;
  top_rules: TopRule[];
  top_principles: TopPrinciple[];
  ai_calls_saved: number;
  pending_manual_reviews?: number;
  open_critical_serious?: number;
  verified_repair_rate?: number | null;
}

export interface ActionReviewItem {
  id: string;
  issue_id: string;
  scan_id: string;
  repair_id: string | null;
  rule_id: string;
  status: ManualReviewStatus;
  category: string;
  refusal_reason: string;
  created_at: string;
}

export interface ActionVerificationItem {
  id: string;
  repair_id: string;
  issue_id: string;
  scan_id: string;
  rule_id: string;
  status: VerificationStatus;
  new_violations: number;
  nodes_resolved: number;
  nodes_total: number;
  created_at: string;
}

export interface ActionRepairItem {
  id: string;
  issue_id: string;
  scan_id: string;
  rule_id: string;
  provider: string;
  status: string;
  patch_kind: string;
  language: string;
  created_at: string;
}

export interface ActionIssueItem {
  id: string;
  scan_id: string;
  rule_id: string;
  impact: Impact;
  title: string;
  node_count: number;
  target_input: string;
  page_title: string | null;
}

export interface ActionCenter {
  pending_manual_reviews_count: number;
  open_manual_reviews_count: number;
  failed_verifications_count: number;
  unverified_repairs_count: number;
  critical_issues_count: number;
  pending_manual_reviews: ActionReviewItem[];
  failed_verifications: ActionVerificationItem[];
  unverified_repairs: ActionRepairItem[];
  critical_issues: ActionIssueItem[];
}

export interface CrossScanIssue {
  id: string;
  scan_id: string;
  scan_target: string;
  scan_title: string | null;
  scan_created_at: string;
  rule_id: string;
  impact: Impact;
  principle: string | null;
  title: string;
  node_count: number;
  repair_count: number;
  latest_verification_status: VerificationStatus | null;
  open_manual_reviews: number;
}

export type ManualReviewStatus =
  | "pending"
  | "in_progress"
  | "awaiting_evidence"
  | "resolved"
  | "closed";

export interface ManualReviewHistoryEntry {
  id: string;
  from_status: string | null;
  to_status: string;
  action: string;
  actor_id: string | null;
  note: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface ManualReview {
  id: string;
  issue_id: string;
  scan_id: string;
  repair_id: string | null;
  rule_id: string;
  status: ManualReviewStatus;
  category: string;
  refusal_reason: string;
  missing_evidence: string[];
  affected_elements: string[];
  recommended_action: string;
  verification_requirements: string[];
  review_notes: string | null;
  reviewer_id: string | null;
  resolution: string | null;
  resolved_at: string | null;
  closed_reason: string | null;
  created_at: string;
  updated_at: string;
  history: ManualReviewHistoryEntry[];
}

export interface ManualReviewList {
  items: ManualReview[];
  total: number;
  page: number;
  page_size: number;
  has_more: boolean;
}

export interface TrendPoint {
  date: string;
  target: string | null;
  score: number | null;
  issues: number;
  scans: number;
}

export interface IssueDetail extends Issue {
  scan: IssueScanContext;
  explanation: Explanation | null;
  repairs: Repair[];
}
