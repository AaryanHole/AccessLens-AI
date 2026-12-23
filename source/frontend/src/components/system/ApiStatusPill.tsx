import { useHealth } from "@/hooks/useSystemStatus";

import { Badge, StatusDot, type StatusTone } from "@/components/ui";

export function ApiStatusPill() {
  const { data, error, loading } = useHealth();

  let tone: StatusTone = "idle";
  let label = "Checking API";
  let badge: "neutral" | "ok" | "warn" | "danger" = "neutral";

  if (error) {
    tone = "danger";
    badge = "danger";
    label = "API unreachable";
  } else if (data) {
    if (data.status === "ok") {
      tone = "ok";
      badge = "ok";
      label = "API healthy";
    } else {
      tone = "warn";
      badge = "warn";
      label = "API degraded";
    }
  } else if (!loading) {
    tone = "idle";
    label = "API unknown";
  }

  return (
    <Badge tone={badge} icon={<StatusDot tone={tone} pulse={loading} />}>
      {label}
    </Badge>
  );
}
