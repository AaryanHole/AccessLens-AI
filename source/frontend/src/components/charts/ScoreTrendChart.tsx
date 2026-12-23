import { useState } from "react";

import type { TrendPoint } from "@/api/types";
import { cn } from "@/lib/cn";
import { formatDay } from "@/lib/format";

interface ScoreTrendChartProps {
  points: TrendPoint[];
  selectedDay: string | null;
  onSelectDay: (day: string | null) => void;
}

const WIDTH = 720;
const HEIGHT = 240;
const PAD = { left: 36, right: 16, top: 18, bottom: 28 };
const GRID = [100, 75, 50, 25, 0];

function xAt(index: number, count: number): number {
  if (count <= 1) return PAD.left + (WIDTH - PAD.left - PAD.right) / 2;
  return PAD.left + (index * (WIDTH - PAD.left - PAD.right)) / (count - 1);
}

function yAt(score: number): number {
  const inner = HEIGHT - PAD.top - PAD.bottom;
  return PAD.top + (1 - Math.min(100, Math.max(0, score)) / 100) * inner;
}

/** Average Health Score per stored day, with a hover/focus tooltip and day drill-down. */
export function ScoreTrendChart({ points, selectedDay, onSelectDay }: ScoreTrendChartProps) {
  const [hovered, setHovered] = useState<number | null>(null);

  const usable = points
    .filter((point): point is TrendPoint & { score: number } => point.score !== null)
    .sort((a, b) => a.date.localeCompare(b.date));

  if (usable.length === 0) {
    return (
      <div className="flex h-56 flex-col items-center justify-center rounded-xl border border-dashed border-white/10 bg-white/[0.015] px-4 text-center">
        <p className="text-sm text-mist-300">No completed scans in this range.</p>
        <p className="mt-1 text-xs text-mist-500">
          Only completed scans with a Health Score appear on this chart.
        </p>
      </div>
    );
  }

  const line = usable
    .map(
      (point, index) =>
        `${index === 0 ? "M" : "L"} ${xAt(index, usable.length).toFixed(1)} ${yAt(point.score).toFixed(1)}`,
    )
    .join(" ");
  const area =
    usable.length > 1
      ? `${line} L ${xAt(usable.length - 1, usable.length).toFixed(1)} ${HEIGHT - PAD.bottom} L ${xAt(0, usable.length).toFixed(1)} ${HEIGHT - PAD.bottom} Z`
      : null;

  const selectedIndex = usable.findIndex((point) => point.date === selectedDay);
  const activeIndex = hovered ?? (selectedIndex >= 0 ? selectedIndex : null);
  const activePoint = activeIndex === null ? null : usable[activeIndex];
  const activeLeft =
    activeIndex === null ? 0 : (xAt(activeIndex, usable.length) / WIDTH) * 100;
  const activeTop =
    activePoint === null ? 0 : (yAt(activePoint.score) / HEIGHT) * 100;

  const labelIndices =
    usable.length <= 3
      ? usable.map((_, index) => index)
      : [0, Math.floor((usable.length - 1) / 2), usable.length - 1];

  return (
    <div className="space-y-2">
      <div className="relative h-60 w-full sm:h-64" role="group" aria-label="Health score trend by day">
        <svg
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          preserveAspectRatio="none"
          className="absolute inset-0 h-full w-full"
          aria-hidden="true"
        >
          {GRID.map((value) => (
            <line
              key={value}
              x1={PAD.left}
              x2={WIDTH - PAD.right}
              y1={yAt(value)}
              y2={yAt(value)}
              stroke="currentColor"
              className={value === 0 ? "text-white/15" : "text-white/[0.06]"}
              strokeWidth="1"
              vectorEffect="non-scaling-stroke"
            />
          ))}
          {area ? <path d={area} className="fill-accent-400/[0.08]" /> : null}
          <path
            d={line}
            fill="none"
            stroke="currentColor"
            className="text-accent-400"
            strokeWidth="2"
            strokeLinejoin="round"
            strokeLinecap="round"
            vectorEffect="non-scaling-stroke"
          />
        </svg>

        {GRID.map((value) => (
          <span
            key={value}
            className="absolute left-0 -translate-y-1/2 font-mono text-[10px] text-mist-600"
            style={{ top: `${(yAt(value) / HEIGHT) * 100}%` }}
            aria-hidden="true"
          >
            {value}
          </span>
        ))}

        {usable.map((point, index) => {
          const selected = point.date === selectedDay;
          const className = cn(
            "al-focus absolute flex h-9 w-9 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full transition",
          );
          return (
            <button
              key={`${point.date}-${index}`}
              type="button"
              className={className}
              style={{
                left: `${(xAt(index, usable.length) / WIDTH) * 100}%`,
                top: `${(yAt(point.score) / HEIGHT) * 100}%`,
              }}
              onMouseEnter={() => setHovered(index)}
              onMouseLeave={() => setHovered(null)}
              onFocus={() => setHovered(index)}
              onBlur={() => setHovered(null)}
              onClick={() => onSelectDay(selected ? null : point.date)}
              aria-pressed={selected}
              aria-label={`${formatDay(point.date)}: average Health Score ${Math.round(
                point.score,
              )}, ${point.scans} scan${point.scans === 1 ? "" : "s"}, ${point.issues} issue${
                point.issues === 1 ? "" : "s"
              }. ${
                selected
                  ? "Selected. Activate to clear the day filter."
                  : "Activate to filter recent scans to this day."
              }`}
            >
              <span
                aria-hidden="true"
                className={cn(
                  "block rounded-full border-2 transition",
                  selected
                    ? "h-3.5 w-3.5 border-accent-200 bg-accent-300 shadow-[0_0_0_4px_rgb(69_224_198/0.16)]"
                    : "h-2.5 w-2.5 border-ink-900 bg-accent-400 hover:scale-125",
                )}
              />
            </button>
          );
        })}

        {activePoint ? (
          <div
            className={cn(
              "pointer-events-none absolute z-10 w-max max-w-[13rem] -translate-x-1/2 rounded-xl border border-white/10 bg-ink-800/95 px-3 py-2 shadow-[0_16px_40px_-20px_rgb(0_0_0/0.9)] backdrop-blur",
              activeTop < 30 ? "translate-y-3" : "-translate-y-[calc(100%+14px)]",
            )}
            style={{
              left: `${Math.min(88, Math.max(12, activeLeft))}%`,
              top: `${activeTop}%`,
            }}
          >
            <p className="text-[11px] font-semibold text-mist-100">
              {formatDay(activePoint.date)}
            </p>
            <p className="mt-0.5 text-sm font-semibold text-accent-300">
              {Math.round(activePoint.score)}
              <span className="ml-1 text-[10px] font-normal uppercase tracking-wide text-mist-500">
                avg score
              </span>
            </p>
            <p className="mt-0.5 text-[11px] text-mist-500">
              {activePoint.scans} scan{activePoint.scans === 1 ? "" : "s"} ·{" "}
              {activePoint.issues} issue{activePoint.issues === 1 ? "" : "s"}
            </p>
          </div>
        ) : null}

        {labelIndices.map((index) => (
          <span
            key={`label-${usable[index].date}`}
            className="absolute -translate-x-1/2 whitespace-nowrap text-[10px] text-mist-600"
            style={{
              left: `${(xAt(index, usable.length) / WIDTH) * 100}%`,
              bottom: 0,
            }}
            aria-hidden="true"
          >
            {formatDay(usable[index].date)}
          </span>
        ))}
      </div>
      <p className="text-[11px] text-mist-600">
        <span className="text-mist-400">Measured</span> · average of stored completed scans on a
        0–100 scale. Select a point to filter the recent scans below.
      </p>
    </div>
  );
}
