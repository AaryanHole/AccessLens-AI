import { useMemo } from "react";
import type { RefObject } from "react";

import { cn } from "@/lib/cn";

const BASE_CSP =
  "default-src 'none'; style-src 'unsafe-inline'; img-src data:; " +
  "form-action 'none'; base-uri 'none'";

/** Demos need their own inline script (the keyboard trap teaches focus behaviour). */
const SCRIPT_CSP = BASE_CSP.replace("form-action", "script-src 'unsafe-inline'; form-action");

const PREVIEW_STYLE =
  "body{margin:0;padding:20px;font-family:system-ui,-apple-system,'Segoe UI',sans-serif;" +
  "color:#111;background:#fff;line-height:1.5;}" +
  "p{margin:0 0 .8em;} a{color:#0b5cad;} label{display:block;margin-bottom:.35em;}" +
  "img{max-width:100%;height:auto;} input,select,button{font:inherit;}" +
  "table{border-collapse:collapse;width:100%;} td,th{border:1px solid #ccc;padding:4px 6px;}";

export function sandboxDocument(html: string, title: string, allowScripts = false): string {
  const csp = `<meta http-equiv="Content-Security-Policy" content="${
    allowScripts ? SCRIPT_CSP : `${BASE_CSP}; script-src 'none'`
  }">`;
  const style = `<style>${PREVIEW_STYLE}</style>`;
  const head = `<meta charset="utf-8">${csp}${style}`;
  const body = html.trim();

  if (/<html[\s>]/i.test(body)) {
    if (/<head[^>]*>/i.test(body)) {
      return body.replace(/<head[^>]*>/i, (match) => `${match}${head}`);
    }
    return body.replace(/<html[^>]*>/i, (match) => `${match}<head>${head}</head>`);
  }

  return (
    `<!doctype html><html lang="en"><head>${head}<title>${title.replace(/[<>&"]/g, "")}</title>` +
    `</head><body>${body}</body></html>`
  );
}

interface SandboxFrameProps {
  html: string;
  title: string;
  className?: string;
  /**
   * Only the bundled teaching demos set this. Repair previews keep the default
   * (no scripts at all), and no frame ever gets `allow-same-origin`.
   */
  allowScripts?: boolean;
  frameRef?: RefObject<HTMLIFrameElement | null>;
  eager?: boolean;
}

/**
 * The security boundary for third-party and AI-generated markup.
 *
 * No `allow-same-origin`; the CSP inside the document blocks forms and every
 * network fetch. The height is fixed because auto-height would require
 * same-origin access, which is exactly what we must not grant.
 */
export function SandboxFrame({
  html,
  title,
  className,
  allowScripts = false,
  frameRef,
  eager = false,
}: SandboxFrameProps) {
  const doc = useMemo(
    () => sandboxDocument(html, title, allowScripts),
    [html, title, allowScripts],
  );

  return (
    <iframe
      ref={frameRef}
      title={title}
      srcDoc={doc}
      sandbox={allowScripts ? "allow-scripts" : ""}
      referrerPolicy="no-referrer"
      loading={eager ? "eager" : "lazy"}
      className={cn(
        "h-64 w-full rounded-xl border border-white/10 bg-white",
        className,
      )}
    />
  );
}
