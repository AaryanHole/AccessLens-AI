import type { Impact } from "@/api/types";
import { Badge, type BadgeTone } from "@/components/ui";

const TONE: Record<Impact, BadgeTone> = {
  critical: "danger",
  serious: "warn",
  moderate: "neutral",
  minor: "muted",
};

const LABEL: Record<Impact, string> = {
  critical: "Critical",
  serious: "Serious",
  moderate: "Moderate",
  minor: "Minor",
};

export function severityLabel(impact: string): string {
  return LABEL[impact as Impact] ?? impact;
}

export function SeverityBadge({ impact }: { impact: string }) {
  return (
    <Badge tone={TONE[impact as Impact] ?? "neutral"}>
      <span aria-hidden="true">◆</span>
      {severityLabel(impact)}
    </Badge>
  );
}
