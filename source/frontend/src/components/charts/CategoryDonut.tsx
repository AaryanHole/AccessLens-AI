import type { TopPrinciple } from "@/api/types";
import { cn } from "@/lib/cn";

const COLORS = ["#45e0c6", "#9498ff", "#ff9f6b", "#ffd479"];

interface CategoryDonutProps {
  items: TopPrinciple[];
  active: string | null;
  onSelect: (principle: string | null) => void;
}

/**
 * POUR principle split. The legend is the filter control: a selected principle
 * filters the top-rules list on the dashboard. The centre shows its value.
 */
export function CategoryDonut({ items, active, onSelect }: CategoryDonutProps) {
  const total = items.reduce((sum, item) => sum + item.count, 0);

  if (total === 0) {
    return (
      <div className="flex h-48 flex-col items-center justify-center rounded-xl border border-dashed border-white/10 bg-white/[0.015] px-4 text-center">
        <p className="text-sm text-mist-300">No issues in this range.</p>
        <p className="mt-1 text-xs text-mist-500">Principle breakdown appears after a scan.</p>
      </div>
    );
  }

  const radius = 48;
  const circumference = 2 * Math.PI * radius;
  let offset = 0;
  const slices = items.map((item, index) => {
    const fraction = item.count / total;
    const length = fraction * circumference;
    const slice = (
      <circle
        key={item.principle}
        cx="64"
        cy="64"
        r={radius}
        fill="none"
        stroke={COLORS[index % COLORS.length]}
        strokeWidth="15"
        strokeDasharray={`${length} ${circumference - length}`}
        strokeDashoffset={-offset}
        transform="rotate(-90 64 64)"
        className={cn(
          "transition-opacity duration-200",
          active && active !== item.principle ? "opacity-25" : "opacity-100",
        )}
      >
        <title>
          {item.principle}: {item.count} findings ({Math.round(fraction * 100)}%)
        </title>
      </circle>
    );
    offset += length;
    return slice;
  });

  const activeItem = items.find((item) => item.principle === active) ?? null;

  return (
    <div className="flex flex-col items-center gap-5">
      <div className="relative h-36 w-36 shrink-0">
        <svg
          viewBox="0 0 128 128"
          className="h-full w-full"
          role="img"
          aria-label="Issues by WCAG principle"
        >
          {slices}
        </svg>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
          <span className="text-xl font-semibold tabular-nums tracking-tight text-mist-50">
            {activeItem ? activeItem.count : total}
          </span>
          <span className="mt-0.5 max-w-[5.5rem] truncate text-[10px] uppercase tracking-[0.12em] text-mist-600">
            {activeItem ? activeItem.principle : "findings"}
          </span>
        </div>
      </div>

      <ul className="w-full min-w-0 space-y-0.5">
        {items.map((item, index) => {
          const selected = active === item.principle;
          const percent = Math.round((item.count / total) * 100);
          return (
            <li key={item.principle}>
              <button
                type="button"
                onClick={() => onSelect(selected ? null : item.principle)}
                aria-pressed={selected}
                className={cn(
                  "al-focus flex w-full items-center gap-2 rounded-lg px-1.5 py-1 text-left text-xs transition",
                  selected
                    ? "bg-accent-400/10 shadow-[inset_0_0_0_1px_rgb(69_224_198/0.3)]"
                    : "hover:bg-white/[0.04]",
                )}
              >
                <span
                  aria-hidden="true"
                  className="h-2 w-2 shrink-0 rounded-full"
                  style={{ backgroundColor: COLORS[index % COLORS.length] }}
                />
                <span
                  className={cn(
                    "flex-1 truncate capitalize",
                    selected ? "text-accent-200" : "text-mist-300",
                  )}
                >
                  {item.principle}
                </span>
                <span className="font-mono text-[10px] text-mist-500">{percent}%</span>
                <span className="w-6 text-right font-mono text-mist-400">{item.count}</span>
                <span className="sr-only">
                  {selected
                    ? "Selected. Activate to clear the principle filter."
                    : "Activate to filter the top rules to this principle."}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
