import type { ScanStatus } from "@/api/types";
import { Badge, StatusDot, type BadgeTone, type StatusTone } from "@/components/ui";

const TONE: Record<ScanStatus, { badge: BadgeTone; dot: StatusTone }> = {
  queued: { badge: "neutral", dot: "idle" },
  running: { badge: "accent", dot: "warn" },
  completed: { badge: "ok", dot: "ok" },
  failed: { badge: "danger", dot: "danger" },
  cancelled: { badge: "warn", dot: "idle" },
};

const LABEL: Record<ScanStatus, string> = {
  queued: "Queued",
  running: "Running",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
};

export function ScanStatusBadge({ status }: { status: ScanStatus }) {
  const tone = TONE[status] ?? TONE.queued;
  return (
    <Badge tone={tone.badge} icon={<StatusDot tone={tone.dot} pulse={status === "running"} />}>
      {LABEL[status] ?? status}
    </Badge>
  );
}
