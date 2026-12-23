import type { Demo } from "@/api/types";
import { Badge } from "@/components/ui";
import { cn } from "@/lib/cn";

interface DemoCardProps {
  demo: Demo;
  selected: boolean;
  onSelect: () => void;
}

export function DemoCard({ demo, selected, onSelect }: DemoCardProps) {
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      className={cn(
        "al-focus flex h-full w-full flex-col gap-2 rounded-2xl border p-4 text-left transition",
        selected
          ? "border-accent-400/50 bg-accent-400/[0.07] shadow-[inset_0_0_0_1px_rgb(69_224_198/0.25)]"
          : "border-white/[0.07] bg-ink-850/70 hover:border-white/20 hover:bg-white/[0.04]",
      )}
    >
      <span className="flex items-start justify-between gap-2">
        <span className="text-sm font-semibold text-mist-50">
          {demo.order}. {demo.title}
        </span>
        <Badge tone={selected ? "accent" : "muted"}>{demo.difficulty}</Badge>
      </span>
      <span className="block text-xs leading-relaxed text-mist-500">{demo.summary}</span>
      <span className="mt-auto flex flex-wrap gap-1.5 pt-1">
        <Badge tone="neutral">lesson: {demo.rule}</Badge>
        {demo.manual_only ? (
          <Badge tone="warn">axe reports nothing</Badge>
        ) : (
          <Badge tone="muted">
            {demo.expected_rules.length} expected rule{demo.expected_rules.length === 1 ? "" : "s"}
          </Badge>
        )}
        {demo.accessible_slug ? <Badge tone="muted">has accessible variant</Badge> : null}
      </span>
    </button>
  );
}
