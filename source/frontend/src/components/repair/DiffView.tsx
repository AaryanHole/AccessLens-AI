interface DiffViewProps {
  diff: string | null;
}

interface DiffLine {
  key: number;
  text: string;
  kind: "added" | "removed" | "hunk" | "header" | "context";
}

function classify(line: string): DiffLine["kind"] {
  if (line.startsWith("+++") || line.startsWith("---")) return "header";
  if (line.startsWith("+")) return "added";
  if (line.startsWith("-")) return "removed";
  if (line.startsWith("@@")) return "hunk";
  return "context";
}

const STYLES: Record<DiffLine["kind"], string> = {
  added: "bg-ok-400/[0.08] text-ok-400",
  removed: "bg-critical-500/[0.08] text-critical-300",
  hunk: "bg-accent-400/[0.06] text-accent-300",
  header: "text-mist-500",
  context: "text-mist-300",
};

export function DiffView({ diff }: DiffViewProps) {
  if (!diff) {
    return (
      <p className="rounded-xl border border-dashed border-white/10 px-4 py-6 text-center text-sm text-mist-500">
        No unified diff was stored for this patch.
      </p>
    );
  }

  const lines: DiffLine[] = diff.split("\n").map((text, index) => ({
    key: index,
    text: text || " ",
    kind: classify(text),
  }));

  return (
    <div className="space-y-2">
      <p className="flex flex-wrap items-center gap-3 text-[11px] text-mist-500">
        <span>
          <span className="font-mono text-ok-400">+</span> added
        </span>
        <span>
          <span className="font-mono text-critical-300">−</span> removed
        </span>
        <span>Markers are text, so the diff is readable without colour.</span>
      </p>
      <pre
        tabIndex={0}
        aria-label="Unified patch diff"
        className="max-h-80 overflow-auto rounded-xl border border-white/[0.07] bg-ink-950/80 p-3 font-mono text-[11px] leading-relaxed"
      >
        <code>
          {lines.map((line) => (
            <span key={line.key} className={`block whitespace-pre-wrap px-1 ${STYLES[line.kind]}`}>
              {line.text}
            </span>
          ))}
        </code>
      </pre>
    </div>
  );
}
