import { CircleDot, Loader2 } from "lucide-react";

import type { Scan, ScanEvent } from "@/api/types";
import { cn } from "@/lib/cn";
import { formatClockTime } from "@/lib/format";

const STAGES = [
  { id: "queued", label: "Queued" },
  { id: "resolving", label: "Validating target" },
  { id: "navigating", label: "Loading page" },
  { id: "settling", label: "Settling" },
  { id: "injecting_axe", label: "Injecting axe-core" },
  { id: "running_axe", label: "Running rules" },
  { id: "capturing_evidence", label: "Capturing evidence" },
  { id: "scoring", label: "Scoring" },
  { id: "persisting", label: "Saving" },
];

interface ScanProgressProps {
  scan: Scan;
  events?: ScanEvent[];
}

export function ScanProgress({ scan, events = [] }: ScanProgressProps) {
  const currentIndex = STAGES.findIndex((stage) => stage.id === scan.stage);
  const latest = events.length > 0 ? events[events.length - 1] : null;

  return (
    <div className="rounded-2xl border border-white/[0.07] bg-ink-850/70 px-5 py-4">
      <div className="flex items-center gap-2">
        <Loader2 className="h-4 w-4 animate-spin text-accent-400" aria-hidden="true" />
        <p className="text-sm font-medium text-mist-100" role="status">
          {scan.status === "queued" ? "Waiting for a scan slot" : "Scanning"}
        </p>
        <span className="ml-auto font-mono text-[11px] text-mist-600">
          {scan.started_at ? `started ${formatClockTime(new Date(scan.started_at))}` : ""}
        </span>
      </div>

      <ol className="mt-4 grid gap-1.5 sm:grid-cols-3">
        {STAGES.map((stage, index) => {
          const done = currentIndex > index;
          const active = currentIndex === index;
          return (
            <li
              key={stage.id}
              className={cn(
                "flex items-center gap-2 rounded-lg px-2 py-1.5 text-xs",
                active && "bg-accent-400/10 text-accent-200",
                done && "text-mist-300",
                !done && !active && "text-mist-600",
              )}
            >
              <CircleDot
                aria-hidden="true"
                className={cn("h-3 w-3 shrink-0", active && "animate-pulse")}
              />
              {stage.label}
            </li>
          );
        })}
      </ol>

      {latest ? (
        <p className="mt-3 border-t border-white/[0.06] pt-2 text-xs text-mist-500">{latest.message}</p>
      ) : (
        <p className="mt-3 border-t border-white/[0.06] pt-2 text-xs text-mist-500">
          The page is captured in an isolated browser context; every request is re-validated.
        </p>
      )}
    </div>
  );
}
