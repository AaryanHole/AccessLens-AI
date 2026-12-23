import type { Health } from "@/api/types";

import { Badge, Card, StatusDot, type StatusTone } from "@/components/ui";
import { formatClockTime } from "@/lib/format";

interface SystemStatusCardProps {
  health: Health;
  checkedAt: Date;
}

const BROWSER_TONE: Record<string, StatusTone> = {
  running: "ok",
  stopped: "warn",
  error: "danger",
  disabled: "idle",
};

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-white/[0.05] py-2 last:border-0">
      <dt className="text-xs text-mist-500">{label}</dt>
      <dd className="text-right text-sm text-mist-200">{children}</dd>
    </div>
  );
}

export function SystemStatusCard({ health, checkedAt }: SystemStatusCardProps) {
  const browserTone = BROWSER_TONE[health.browser.status] ?? "idle";

  return (
    <Card
      title="Runtime status"
      description="Reported by the API itself, not inferred by the UI."
      actions={
        <Badge tone={health.status === "ok" ? "ok" : "warn"}>
          {health.status === "ok" ? "All components up" : "Degraded"}
        </Badge>
      }
    >
      <dl>
        <Row label="Version">
          <span className="font-mono">{health.version}</span>
        </Row>
        <Row label="Environment">
          <span className="font-mono">{health.environment}</span>
        </Row>
        <Row label="Uptime">
          <span className="font-mono">{health.uptime_s.toFixed(1)} s</span>
        </Row>
        <Row label="Database">
          <span className="inline-flex items-center gap-2">
            <StatusDot tone={health.db === "ok" ? "ok" : "danger"} />
            {health.db === "ok" ? "SQLite reachable" : "SQLite error"}
          </span>
        </Row>
        {health.db_error ? (
          <Row label="DB error">
            <span className="font-mono text-xs text-critical-300">{health.db_error}</span>
          </Row>
        ) : null}
        <Row label="Chromium">
          <span className="inline-flex items-center gap-2">
            <StatusDot tone={browserTone} />
            <span className="capitalize">{health.browser.status}</span>
          </span>
        </Row>
        {health.browser.error ? (
          <Row label="Browser error">
            <span className="max-w-sm font-mono text-xs text-critical-300">
              {health.browser.error}
            </span>
          </Row>
        ) : null}
        <Row label="axe-core">
          <span className="font-mono">
            {health.axe_version}
            {health.axe_vendored ? " (vendored)" : " (not yet vendored)"}
          </span>
        </Row>
        <Row label="AI provider">
          <span className="font-mono">{health.provider}</span>
        </Row>
        <Row label="Arbitrary URL scans">
          <Badge tone={health.arbitrary_url_scans ? "warn" : "muted"}>
            {health.arbitrary_url_scans ? "enabled" : "disabled"}
          </Badge>
        </Row>
      </dl>
      <p className="mt-3 text-[11px] text-mist-600">
        Last health check at {formatClockTime(checkedAt)}.
      </p>
    </Card>
  );
}
