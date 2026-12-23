import { useMemo } from "react";
import type { RefObject } from "react";

import { SandboxFrame } from "@/components/verify/SandboxFrame";

/**
 * Reports real focus moves to the parent so the keyboard walkthrough can list
 * what actually happened. It records only tag name, a short label and whether the
 * element sits inside the fixture's trap region.
 */
const FOCUS_PROBE = `<script>
(function () {
  function describe(el) {
    var text = el.getAttribute("aria-label") || el.textContent || el.getAttribute("placeholder") || el.value || "";
    return String(text).replace(/\\s+/g, " ").trim().slice(0, 80);
  }
  document.addEventListener("focusin", function (event) {
    var el = event.target;
    if (!el || !el.tagName) return;
    var trap = el.closest ? el.closest("[data-accesslens-trap]") : null;
    parent.postMessage({
      type: "accesslens:focus",
      tag: el.tagName.toLowerCase(),
      label: describe(el),
      inTrap: Boolean(trap),
      trap: trap ? trap.getAttribute("data-accesslens-trap") : null
    }, "*");
  }, true);
})();
</script>`;

function instrument(html: string): string {
  return /<\/body>/i.test(html)
    ? html.replace(/<\/body>/i, `${FOCUS_PROBE}</body>`)
    : `${html}${FOCUS_PROBE}`;
}

interface DemoFrameProps {
  html: string;
  title: string;
  frameRef: RefObject<HTMLIFrameElement | null>;
}

export function DemoFrame({ html, title, frameRef }: DemoFrameProps) {
  const doc = useMemo(() => instrument(html), [html]);

  return (
    <SandboxFrame
      html={doc}
      title={title}
      allowScripts
      eager
      frameRef={frameRef}
      className="h-[26rem]"
    />
  );
}
