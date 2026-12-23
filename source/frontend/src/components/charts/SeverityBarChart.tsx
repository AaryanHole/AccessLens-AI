import type { SeverityCounts } from "@/api/types";
import { cn } from "@/lib/cn";

const ORDER = ["critical", "serious", "moderate", "minor"] as const;
type SeverityKey = (typeof ORDER)[number];

const BAR: Record<SeverityKey, string> = {
  critical: "bg-critical-400",
  serious: "bg-serious-400",
  moderate: "bg-moderate-400",
  minor: "bg-minor-400",
};

const DOT: Record<SeverityKey, string> = {
  critical: "bg-critical-400",
  serious: "bg-serious-400",
  moderate: "bg-moderate-400",
  minor: "bg-minor-400",
};

interface SeverityBarChartProps {
  counts: SeverityCounts;
  active: SeverityKey | null;
  onSelect: (severity: SeverityKey | null) => void;
}

/** Issue mix by axe impact. Each bar is a filter control, not colour-only. */
export function SeverityBarChart({ counts, active, onSelect }: SeverityBarChartProps) {
  const total = ORDER.reduce((sum, key) => sum + counts[key], 0);

  return (
    <div className="space-y-1.5">
      {ORDER.map((key) => {
        const value = counts[key];
        const percent = total > 0 ? (value / total) * 100 : 0;
        const selected = active === key;
        return (
          <button
            key={key}
            type="button"
            onClick={() => onSelect(selected ? null : key)}
            aria-pressed={selected}
            title={`${key}: ${value} of ${total} findings (${Math.round(percent)}%)`}
            className={cn(
              "al-focus grid w-full grid-cols-[5.5rem_1fr_2rem] items-center gap-3 rounded-lg px-1.5 py-1.5 text-left transition",
              selected
                ? "bg-white/[0.06] shadow-[inset_0_0_0_1px_rgb(69_224_198/0.25)]"
                : "hover:bg-white/[0.04]",
            )}
          >
            <span className="flex items-center gap-2 text-xs capitalize text-mist-300">
              <span aria-hidden="true" className={cn("h-1.5 w-1.5 rounded-full", DOT[key])} />
              {key}
            </span>
            <span className="h-2 overflow-hidden rounded-full bg-white/[0.06]">
              <span
                aria-hidden="true"
                className={cn("block h-full rounded-full transition-[width] duration-500", BAR[key])}
                style={{ width: `${percent}%` }}
              />
            </span>
            <span className="text-right font-mono text-xs tabular-nums text-mist-200">
              {value}
            </span>
            <span className="sr-only">
              {selected ? "Selected. Activate to clear." : "Activate to filter the dashboard."}
            </span>
          </button>
        );
      })}

      <div className="mt-3 flex items-center justify-between gap-3 border-t border-white/[0.06] pt-3 text-[11px]">
        <span className="text-mist-500">
          <span className="font-mono tabular-nums text-mist-200">{total}</span> findings
        </span>
        {active ? (
          <button
            type="button"
            onClick={() => onSelect(null)}
            className="al-focus rounded text-mist-500 underline-offset-2 hover:text-mist-200 hover:underline"
          >
            Clear severity
          </button>
        ) : (
          <span className="text-mist-600">Select a bar to filter</span>
        )}
      </div>
    </div>
  );
}
