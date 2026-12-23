import { ImageOff } from "lucide-react";
import { useState } from "react";

import { evidenceUrl } from "@/api/scans";
import type { IssueNode } from "@/api/types";

interface ElementPreviewProps {
  scanId: string;
  node: IssueNode;
}

export function ElementPreview({ scanId, node }: ElementPreviewProps) {
  const [broken, setBroken] = useState(false);
  const selector = node.target_selectors[0] ?? "(no selector)";

  return (
    <div className="min-w-0 space-y-2 rounded-xl border border-white/[0.06] bg-ink-900/50 p-3">
      <p className="font-mono text-[11px] break-all text-accent-300">{selector}</p>

      {node.html_snippet ? (
        <pre
          tabIndex={0}
          className="max-h-32 overflow-auto rounded-lg bg-ink-950/70 p-2 font-mono text-[11px] leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere] text-mist-300"
        >
          {node.html_snippet}
        </pre>
      ) : null}

      {node.failure_summary ? (
        <p className="text-xs leading-relaxed text-mist-400">{node.failure_summary}</p>
      ) : null}

      {node.screenshot_path && !broken ? (
        <figure className="overflow-hidden rounded-lg border border-white/[0.06] bg-ink-950">
          <img
            src={evidenceUrl(scanId, node.screenshot_path)}
            alt={`Captured element for ${selector}`}
            loading="lazy"
            className="max-h-48 w-full object-contain"
            onError={() => setBroken(true)}
          />
          <figcaption className="px-2 py-1 text-[10px] text-mist-600">
            Element screenshot captured during the scan
          </figcaption>
        </figure>
      ) : (
        <p className="flex items-center gap-1.5 text-[11px] text-mist-600">
          <ImageOff className="h-3 w-3" aria-hidden="true" />
          No element screenshot for this node
        </p>
      )}
    </div>
  );
}
