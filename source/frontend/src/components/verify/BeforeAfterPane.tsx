import { useState } from "react";

import { evidenceUrl } from "@/api/scans";
import { Select } from "@/components/ui";
import { cn } from "@/lib/cn";

import { SandboxFrame } from "./SandboxFrame";

interface BeforeAfterPaneProps {
  beforeHtml?: string;
  afterHtml?: string;
  beforeImage?: string | null;
  afterImage?: string | null;
  scanId?: string;
  /** Only used when no verification screenshots exist yet. */
  viewport?: { width: number; height: number };
}

function Pane({
  label,
  html,
  image,
  scanId,
  compact,
}: {
  label: string;
  html?: string;
  image?: string | null;
  scanId?: string;
  compact: boolean;
}) {
  return (
    <figure className="min-w-0 space-y-2">
      <figcaption className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-mist-500">
        <span
          aria-hidden="true"
          className={cn(
            "h-2 w-2 rounded-full",
            label === "Before" ? "bg-critical-400" : "bg-ok-400",
          )}
        />
        {label}
      </figcaption>
      {image && scanId ? (
        <img
          src={evidenceUrl(scanId, image)}
          alt={`${label} screenshot of the sandboxed patch trial`}
          className={cn(
            "w-full rounded-xl border border-white/10 bg-white object-contain",
            compact ? "mx-auto max-w-[380px]" : "h-64",
          )}
        />
      ) : (
        <SandboxFrame
          html={html ?? "<p>No preview was captured for this patch.</p>"}
          title={`${label} patch preview`}
          className={compact ? "mx-auto max-w-[380px]" : undefined}
        />
      )}
    </figure>
  );
}

export function BeforeAfterPane({
  beforeHtml,
  afterHtml,
  beforeImage,
  afterImage,
  scanId,
  viewport,
}: BeforeAfterPaneProps) {
  const [size, setSize] = useState<"desktop" | "mobile">("desktop");
  const compact = size === "mobile" && !beforeImage;
  const hasImages = Boolean(beforeImage && afterImage);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[11px] text-mist-500">
          {hasImages
            ? "Captured from the sandboxed before/after runs."
            : "Fragment preview only. The sandbox trial below is authoritative."}
        </p>
        {hasImages ? (
          viewport ? (
            <span className="text-[11px] text-mist-600">
              Viewport {viewport.width}×{viewport.height}
            </span>
          ) : null
        ) : (
          <div className="flex items-center gap-2">
            <label htmlFor="preview-viewport" className="text-[11px] text-mist-500">
              Preview width
            </label>
            <Select
              id="preview-viewport"
              value={size}
              onChange={(event) => setSize(event.target.value as "desktop" | "mobile")}
              className="h-8 w-28 text-xs"
            >
              <option value="desktop">Desktop</option>
              <option value="mobile">Mobile</option>
            </Select>
          </div>
        )}
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        <Pane
          label="Before"
          html={beforeHtml}
          image={beforeImage}
          scanId={scanId}
          compact={compact}
        />
        <Pane
          label="After"
          html={afterHtml}
          image={afterImage}
          scanId={scanId}
          compact={compact}
        />
      </div>
    </div>
  );
}
