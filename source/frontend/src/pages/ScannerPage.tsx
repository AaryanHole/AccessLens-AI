import { AlertTriangle, Bug, Loader2, ScanSearch } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import { ApiError } from "@/api/client";
import { createScan } from "@/api/scans";
import type { Scan } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, Button, Card, Field, Input, Select } from "@/components/ui";

const VIEWPORTS = {
  desktop: { label: "Desktop · 1280×800", width: 1280, height: 800 },
  mobile: { label: "Mobile · 390×844", width: 390, height: 844 },
} as const;

type ViewportKey = keyof typeof VIEWPORTS;

function isBlockedHost(host: string): boolean {
  const value = host.toLowerCase().replace(/^\[|\]$/g, "");

  if (
    value === "localhost" ||
    value.endsWith(".localhost") ||
    value.endsWith(".local") ||
    value.endsWith(".internal") ||
    value === "metadata.google.internal"
  ) {
    return true;
  }

  const v4 = value.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
  if (v4) {
    const [a, b] = [Number(v4[1]), Number(v4[2])];
    if (a === 127 || a === 10 || a === 0) return true;
    if (a === 192 && b === 168) return true;
    if (a === 172 && b >= 16 && b <= 31) return true;
    if (a === 169 && b === 254) return true;
    if (a === 100 && b >= 64 && b <= 127) return true;
  }

  if (value === "::1" || value === "::" || value.startsWith("fe80:") || value.startsWith("fd")) {
    return true;
  }
  return false;
}

function localValidation(raw: string): string | null {
  const value = raw.trim();
  if (!value) return "Enter a URL to scan.";

  let parsed: URL;
  try {
    parsed = new URL(value);
  } catch {
    return "Include the scheme, for example https://example.com/.";
  }

  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return "Only http:// and https:// URLs can be scanned.";
  }
  if (parsed.username || parsed.password) {
    return "Credentials in a URL are not accepted.";
  }
  if (isBlockedHost(parsed.hostname)) {
    return "Local, private and link-local addresses are blocked by the SSRF guard.";
  }
  return null;
}

export function ScannerPage() {
  const navigate = useNavigate();
  const [url, setUrl] = useState("");
  const [level, setLevel] = useState<"A" | "AA">("AA");
  const [viewport, setViewport] = useState<ViewportKey>("desktop");
  const [bestPractices, setBestPractices] = useState(false);
  const [clientError, setClientError] = useState<string | null>(null);
  const [apiError, setApiError] = useState<ApiError | null>(null);
  const [pending, setPending] = useState<"url" | "fixture" | null>(null);

  const startScan = async (
    payload: Record<string, unknown>,
    source: "url" | "fixture",
  ): Promise<void> => {
    setPending(source);
    setApiError(null);
    try {
      const scan: Scan = await createScan(payload);
      navigate(`/scans/${scan.id}`);
    } catch (cause) {
      setApiError(cause instanceof ApiError ? cause : new ApiError("The scan could not start.", "NETWORK_ERROR", 0, null));
    } finally {
      setPending(null);
    }
  };

  const onSubmit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    const problem = localValidation(url);
    setClientError(problem);
    if (problem) return;

    await startScan(
      {
        url: url.trim(),
        wcag_level: level,
        viewport: {
          width: VIEWPORTS[viewport].width,
          height: VIEWPORTS[viewport].height,
        },
        include_best_practices: bestPractices,
      },
      "url",
    );
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6 animate-rise">
      <PageHeader
        eyebrow="DETECT"
        title="Website Scanner"
        description="The server validates the URL and every request the page makes, captures one page in an isolated browser context, then runs the pinned axe-core 4.14.1 bundle."
      />

      <Card title="Scan a page" description="One page per scan. Nothing on the target site is modified.">
        <form className="space-y-4" onSubmit={onSubmit} noValidate>
          <Field
            label="Page URL"
            htmlFor="scan-url"
            error={clientError}
            hint="http:// or https:// only. Localhost and private address ranges are refused by the server as well."
          >
            <Input
              id="scan-url"
              name="url"
              type="url"
              inputMode="url"
              autoComplete="url"
              placeholder="https://example.com/"
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              aria-invalid={clientError ? true : undefined}
              disabled={pending !== null}
            />
          </Field>

          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="WCAG level" htmlFor="scan-level">
              <Select
                id="scan-level"
                value={level}
                onChange={(event) => setLevel(event.target.value as "A" | "AA")}
                disabled={pending !== null}
              >
                <option value="A">Level A</option>
                <option value="AA">Level AA (recommended)</option>
              </Select>
            </Field>

            <Field label="Viewport" htmlFor="scan-viewport">
              <Select
                id="scan-viewport"
                value={viewport}
                onChange={(event) => setViewport(event.target.value as ViewportKey)}
                disabled={pending !== null}
              >
                {Object.entries(VIEWPORTS).map(([key, value]) => (
                  <option key={key} value={key}>
                    {value.label}
                  </option>
                ))}
              </Select>
            </Field>
          </div>

          <label className="flex items-start gap-2 text-sm text-mist-300">
            <input
              type="checkbox"
              checked={bestPractices}
              onChange={(event) => setBestPractices(event.target.checked)}
              disabled={pending !== null}
              className="mt-0.5 h-4 w-4 rounded border-white/20 bg-ink-900 accent-accent-400"
            />
            <span>
              Include axe best-practice rules
              <span className="block text-xs text-mist-600">
                These are not WCAG success criteria and are labelled separately in the results.
              </span>
            </span>
          </label>

          {apiError ? (
            <div role="alert" className="rounded-xl border border-critical-400/25 bg-critical-500/[0.07] px-3 py-2">
              <p className="flex items-center gap-2 text-sm font-medium text-critical-200">
                <AlertTriangle className="h-4 w-4" aria-hidden="true" />
                {apiError.message}
              </p>
              <p className="mt-1 font-mono text-[11px] text-mist-500">
                {apiError.code}
                {apiError.requestId ? ` · request ${apiError.requestId}` : null}
              </p>
            </div>
          ) : null}

          <div className="flex flex-wrap items-center gap-3">
            <Button
              type="submit"
              variant="primary"
              disabled={pending !== null}
              icon={
                pending === "url" ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <ScanSearch className="h-4 w-4" aria-hidden="true" />
                )
              }
            >
              {pending === "url" ? "Starting scan…" : "Start scan"}
            </Button>

            <Button
              type="button"
              variant="secondary"
              disabled={pending !== null}
              onClick={() => void startScan({ demo_slug: "smoke" }, "fixture")}
              icon={
                pending === "fixture" ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <Bug className="h-4 w-4" aria-hidden="true" />
                )
              }
            >
              Scan bundled fixture
            </Button>

            <Badge tone="muted" className="ml-auto">
              axe-core 4.14.1 · local bundle
            </Badge>
          </div>
        </form>
      </Card>

      <Card title="What this scan can and cannot tell you">
        <ul className="space-y-2 text-sm leading-relaxed text-mist-400">
          <li>
            <strong className="text-mist-200">Can:</strong> find violations of the automated
            subset of WCAG 2.1 A/AA, with selectors, evidence and a transparent score.
          </li>
          <li>
            <strong className="text-mist-200">Cannot:</strong> prove conformance. Keyboard traps,
            focus order and screen-reader announcements need manual testing.
          </li>
          <li>
            <strong className="text-mist-200">Will not:</strong> modify the scanned site, submit
            forms, or follow non-GET requests.
          </li>
        </ul>
      </Card>
    </div>
  );
}
