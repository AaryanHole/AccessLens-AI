import { Construction } from "lucide-react";

import { Badge, Card } from "@/components/ui";
import { phaseLabel } from "@/lib/format";

interface PhaseNoticeProps {
  phase: number;
  title: string;
  description: string;
  bullets?: readonly string[];
}

export function PhaseNotice({ phase, title, description, bullets }: PhaseNoticeProps) {
  return (
    <Card
      title={
        <span className="flex items-center gap-2">
          <Construction className="h-4 w-4 text-moderate-400" aria-hidden="true" />
          {title}
        </span>
      }
      description={description}
      actions={<Badge tone="warn">{phaseLabel(phase)}</Badge>}
    >
      {bullets && bullets.length > 0 ? (
        <ul className="space-y-2">
          {bullets.map((bullet) => (
            <li key={bullet} className="flex items-start gap-2 text-sm text-mist-400">
              <span aria-hidden="true" className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-mist-600" />
              {bullet}
            </li>
          ))}
        </ul>
      ) : null}
      <p className="mt-4 rounded-xl border border-white/[0.06] bg-ink-900/60 px-3 py-2 text-xs leading-relaxed text-mist-500">
        This page is a route stub on purpose. Nothing here scans, explains or repairs anything yet,
        and no button pretends otherwise.
      </p>
    </Card>
  );
}
