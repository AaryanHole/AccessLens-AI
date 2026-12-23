interface ResolutionBarProps {
  resolved: number;
  total: number;
}

/** Resolved means the latest sandbox verification passed with zero new violations. */
export function ResolutionBar({ resolved, total }: ResolutionBarProps) {
  if (total === 0) {
    return (
      <p className="text-xs leading-relaxed text-mist-500">
        No findings in this range, so there is nothing to verify yet.
      </p>
    );
  }

  const unresolved = Math.max(0, total - resolved);
  const percent = Math.round((resolved / total) * 100);

  return (
    <div>
      <div className="flex items-baseline justify-between gap-3 text-xs">
        <span className="text-mist-300">Findings with a verified fix</span>
        <span className="font-mono tabular-nums text-mist-200">
          {resolved}/{total}
        </span>
      </div>
      <div
        className="mt-2 flex h-2.5 overflow-hidden rounded-full bg-white/[0.06]"
        role="img"
        aria-label={`${resolved} of ${total} findings have a sandbox-verified fix`}
      >
        <span aria-hidden="true" className="bg-ok-400/85" style={{ width: `${percent}%` }} />
      </div>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <span className="inline-flex items-center gap-1.5 text-mist-400">
          <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-ok-400" />
          {resolved} resolved
        </span>
        <span className="inline-flex items-center gap-1.5 text-mist-500">
          <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-mist-600" />
          {unresolved} still open
        </span>
      </div>
      <p className="mt-2 text-[11px] leading-relaxed text-mist-600">
        Counts distinct issues whose latest sandbox verification passed with zero new violations
        and resolved at least one node. Partial or failed trials are excluded.
      </p>
    </div>
  );
}
