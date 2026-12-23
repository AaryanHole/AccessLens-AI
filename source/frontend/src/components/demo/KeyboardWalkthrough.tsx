import { Keyboard, RotateCcw, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import type { RefObject } from "react";

import type { Demo, DemoVariant } from "@/api/types";
import { Badge, Button, Card } from "@/components/ui";

interface FocusStop {
  index: number;
  tag: string;
  label: string;
  inTrap: boolean;
  trap: string | null;
}

interface ProbeMessage {
  type?: string;
  tag?: unknown;
  label?: unknown;
  inTrap?: unknown;
  trap?: unknown;
}

interface KeyboardWalkthroughProps {
  demo: Demo;
  variant: DemoVariant;
  frameRef: RefObject<HTMLIFrameElement | null>;
  onReset: () => void;
}

const MAX_STOPS = 12;

export function KeyboardWalkthrough({
  demo,
  variant,
  frameRef,
  onReset,
}: KeyboardWalkthroughProps) {
  const [stops, setStops] = useState<FocusStop[]>([]);

  useEffect(() => {
    setStops([]);
  }, [demo.slug, variant]);

  useEffect(() => {
    function onMessage(event: MessageEvent) {
      if (event.source !== frameRef.current?.contentWindow) return;
      const data = event.data as ProbeMessage | null;
      if (!data || data.type !== "accesslens:focus") return;

      const next: FocusStop = {
        index: 0,
        tag: String(data.tag ?? "element").slice(0, 20),
        label: String(data.label ?? "").slice(0, 80),
        inTrap: Boolean(data.inTrap),
        trap: data.trap ? String(data.trap).slice(0, 80) : null,
      };

      setStops((previous) => {
        const last = previous[previous.length - 1];
        if (
          last &&
          last.tag === next.tag &&
          last.label === next.label &&
          last.inTrap === next.inTrap
        ) {
          return previous;
        }
        const appended = [...previous, { ...next, index: previous.length + 1 }];
        return appended.slice(-MAX_STOPS);
      });
    }

    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [frameRef]);

  const trapped = stops.some((stop) => stop.inTrap);
  const trapName = stops.find((stop) => stop.inTrap)?.trap ?? "the demo";

  return (
    <Card
      title={
        <span className="flex items-center gap-2">
          <Keyboard className="h-4 w-4 text-accent-400" aria-hidden="true" />
          Keyboard walkthrough
        </span>
      }
      description="Live focus recording from the preview. Click into the demo, then press Tab."
      actions={
        <Button
          variant="ghost"
          size="sm"
          onClick={() => {
            setStops([]);
            onReset();
          }}
          icon={<RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />}
        >
          Reset
        </Button>
      }
    >
      <p className="text-xs leading-relaxed text-mist-500">{demo.keyboard.hint}</p>

      {demo.manual_only ? (
        <p className="mt-3 rounded-xl border border-moderate-400/25 bg-moderate-400/[0.07] px-3 py-2 text-xs leading-relaxed text-moderate-200">
          axe-core reports no violation on this fixture. The failure only exists when a
          person presses keys, which is exactly why automated testing cannot be the
          whole audit.
        </p>
      ) : null}

      {stops.length === 0 ? (
        <p className="mt-3 text-sm text-mist-400" role="status">
          No focus stops recorded yet.
        </p>
      ) : (
        <ol className="mt-3 space-y-1.5">
          {stops.map((stop) => (
            <li
              key={`${stop.index}-${stop.tag}-${stop.label}`}
              className="flex flex-wrap items-center gap-2 text-xs"
            >
              <span className="font-mono text-[11px] text-mist-600">{stop.index}</span>
              <span className="font-mono text-mist-300">{stop.tag}</span>
              <span className="text-mist-400">
                {stop.label ? `“${stop.label}”` : "(no text)"}
              </span>
              {stop.inTrap ? <Badge tone="warn">inside trap</Badge> : null}
            </li>
          ))}
        </ol>
      )}

      {trapped ? (
        <p
          role="status"
          className="mt-3 flex items-start gap-2 rounded-xl border border-moderate-400/30 bg-moderate-400/[0.08] px-3 py-2 text-xs leading-relaxed text-moderate-200"
        >
          <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>
            Focus stayed inside “{trapName}”. That is the trap: Tab never reaches the
            rest of the page. Press Escape in the preview to release it.
          </span>
        </p>
      ) : null}
    </Card>
  );
}
