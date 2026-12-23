import { Check, Copy, TriangleAlert } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui";

type CopyState = "idle" | "copied" | "failed";

interface CopyFixButtonProps {
  code: string;
  label?: string;
}

export function CopyFixButton({ code, label = "Copy fix" }: CopyFixButtonProps) {
  const [state, setState] = useState<CopyState>("idle");
  const timer = useRef<number | null>(null);

  useEffect(
    () => () => {
      if (timer.current !== null) window.clearTimeout(timer.current);
    },
    [],
  );

  const onCopy = async (): Promise<void> => {
    try {
      if (!navigator.clipboard?.writeText) throw new Error("clipboard unavailable");
      await navigator.clipboard.writeText(code);
      setState("copied");
    } catch {
      setState("failed");
    }
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setState("idle"), 4000);
  };

  return (
    <span className="inline-flex items-center gap-2">
      <Button
        variant="secondary"
        size="sm"
        onClick={() => void onCopy()}
        icon={
          state === "copied" ? (
            <Check className="h-3.5 w-3.5" aria-hidden="true" />
          ) : state === "failed" ? (
            <TriangleAlert className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <Copy className="h-3.5 w-3.5" aria-hidden="true" />
          )
        }
      >
        {state === "copied" ? "Copied" : state === "failed" ? "Copy failed" : label}
      </Button>
      <span role="status" aria-live="polite" className="text-[11px] text-mist-500">
        {state === "copied"
          ? "Patch copied to the clipboard."
          : state === "failed"
            ? "Clipboard access was refused. Select the code and copy it manually."
            : ""}
      </span>
    </span>
  );
}
