import { Accessibility, Loader2, RefreshCw, ScanSearch, ShieldCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ApiError } from "@/api/client";
import { createDemoScan, fetchDemoPreview, fetchDemos } from "@/api/demos";
import type { Demo, DemoVariant } from "@/api/types";
import { AccessibleToggle } from "@/components/demo/AccessibleToggle";
import { DemoCatalog } from "@/components/demo/DemoCatalog";
import { DemoFrame } from "@/components/demo/DemoFrame";
import { KeyboardWalkthrough } from "@/components/demo/KeyboardWalkthrough";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, Button, buttonClass, Card, ErrorState, Skeleton } from "@/components/ui";
import { useApiResource } from "@/hooks/useApiResource";

function expectedFor(demo: Demo, variant: DemoVariant): string[] {
  return variant === "accessible" ? demo.accessible_expected_rules : demo.expected_rules;
}

export function SimulatorPage() {
  const navigate = useNavigate();
  const catalog = useApiResource(fetchDemos);
  const [selected, setSelected] = useState<string | null>(null);
  const [variant, setVariant] = useState<DemoVariant>("broken");
  const [session, setSession] = useState(0);
  const [scanning, setScanning] = useState(false);
  const [scanError, setScanError] = useState<ApiError | null>(null);
  const frameRef = useRef<HTMLIFrameElement>(null);

  const demos = catalog.data?.items ?? [];
  const demo = demos.find((item) => item.slug === selected) ?? demos[0] ?? null;

  useEffect(() => {
    if (!selected && demos.length > 0) setSelected(demos[0].slug);
  }, [demos, selected]);

  const previewSlug = demo
    ? variant === "accessible" && demo.accessible_slug
      ? demo.accessible_slug
      : demo.slug
    : null;

  const preview = useApiResource<string>(
    (signal) => (previewSlug ? fetchDemoPreview(previewSlug, signal) : Promise.resolve("")),
    [previewSlug],
  );

  const onSelect = (slug: string) => {
    setSelected(slug);
    setVariant("broken");
    setSession((value) => value + 1);
    setScanError(null);
  };

  const onScan = async (): Promise<void> => {
    if (!demo) return;
    setScanning(true);
    setScanError(null);
    try {
      const scan = await createDemoScan(demo.slug, variant);
      navigate(`/scans/${scan.id}`);
    } catch (cause) {
      setScanError(
        cause instanceof ApiError
          ? cause
          : new ApiError("The demo scan could not be started.", "NETWORK_ERROR", 0, null),
      );
    } finally {
      setScanning(false);
    }
  };

  const expected = demo ? expectedFor(demo, variant) : [];

  return (
    <div className="mx-auto max-w-6xl space-y-6 animate-rise">
      <PageHeader
        eyebrow="EXPERIENCE"
        title="Experience Simulator"
        description="Four teaching fixtures, each with a broken and an accessible variant. Every preview is the real document, and every scan is a real Chromium + axe-core 4.14.1 run that persists its own findings."
        actions={
          <Button
            variant="secondary"
            onClick={catalog.reload}
            disabled={catalog.loading}
            icon={
              <RefreshCw
                className={catalog.loading ? "h-4 w-4 animate-spin" : "h-4 w-4"}
                aria-hidden="true"
              />
            }
          >
            Refresh catalogue
          </Button>
        }
      />

      {catalog.error ? <ErrorState error={catalog.error} onRetry={catalog.reload} /> : null}

      <Card
        title="Demo catalogue"
        description={
          catalog.data
            ? `${catalog.data.total} fixtures · axe-core ${catalog.data.axe_version} · expected findings come from the manifest`
            : "Loading fixtures…"
        }
      >
        {catalog.loading && !catalog.data ? (
          <div className="grid gap-3 sm:grid-cols-2">
            <Skeleton className="h-40 rounded-2xl" />
            <Skeleton className="h-40 rounded-2xl" />
            <Skeleton className="h-40 rounded-2xl" />
            <Skeleton className="h-40 rounded-2xl" />
          </div>
        ) : (
          <DemoCatalog demos={demos} selectedSlug={demo?.slug ?? null} onSelect={onSelect} />
        )}
        {catalog.data ? (
          <p className="mt-4 rounded-xl border border-white/[0.06] bg-ink-900/60 px-3 py-2 text-[11px] leading-relaxed text-mist-500">
            {catalog.data.note}
          </p>
        ) : null}
      </Card>

      {demo ? (
        <Card
          title={`${demo.order}. ${demo.title}`}
          description={demo.lesson}
          actions={
            <AccessibleToggle
              checked={variant === "accessible"}
              disabled={!demo.accessible_slug}
              onChange={(checked) => {
                setVariant(checked ? "accessible" : "broken");
                setSession((value) => value + 1);
                setScanError(null);
              }}
            />
          }
        >
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="neutral">variant: {variant}</Badge>
            <Badge tone="muted">axe version {catalog.data?.axe_version ?? "4.14.1"}</Badge>
            {expected.length > 0 ? (
              expected.map((rule) => (
                <Badge key={rule} tone="warn">
                  expected: {rule}
                </Badge>
              ))
            ) : (
              <Badge tone="ok">0 expected axe violations</Badge>
            )}
            {demo.scan_options.include_best_practices ? (
              <Badge tone="muted">best-practice rules on</Badge>
            ) : null}
          </div>

          <div className="mt-4 grid gap-4 lg:grid-cols-[1.15fr_1fr]">
            <div className="space-y-3">
              {preview.error ? (
                <ErrorState
                  error={preview.error}
                  onRetry={preview.reload}
                  title="The fixture could not be loaded"
                />
              ) : preview.loading && !preview.data ? (
                <Skeleton className="h-[26rem] rounded-xl" />
              ) : preview.data ? (
                <DemoFrame
                  key={`${demo.slug}-${variant}-${session}`}
                  html={preview.data}
                  title={`${demo.title} (${variant}) live preview`}
                  frameRef={frameRef}
                />
              ) : null}

              <div className="flex flex-wrap items-center gap-2">
                <Button
                  variant="primary"
                  onClick={() => void onScan()}
                  disabled={scanning}
                  icon={
                    scanning ? (
                      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    ) : (
                      <ScanSearch className="h-4 w-4" aria-hidden="true" />
                    )
                  }
                >
                  {scanning ? "Starting scan…" : `Scan the ${variant} variant`}
                </Button>
                <Link to="/scans" className={buttonClass("secondary", "md")}>
                  Scan history
                </Link>
              </div>

              {scanError ? <ErrorState error={scanError} title="The scan did not start" /> : null}

              <p className="text-[11px] leading-relaxed text-mist-600">
                The scan runs with every network request aborted, records real evidence and
                stores a new scan row. Nothing is precomputed.
              </p>
            </div>

            <KeyboardWalkthrough
              demo={demo}
              variant={variant}
              frameRef={frameRef}
              onReset={() => setSession((value) => value + 1)}
            />
          </div>
        </Card>
      ) : null}

      <Card
        title={
          <span className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-accent-400" aria-hidden="true" />
            Why one of these demos scans clean
          </span>
        }
        description="Demonstrating the limit of automation is the point of this phase."
      >
        <div className="flex items-start gap-3">
          <Accessibility className="mt-0.5 h-5 w-5 shrink-0 text-mist-500" aria-hidden="true" />
          <div className="space-y-2 text-sm leading-relaxed text-mist-400">
            <p>
              The keyboard-trap fixture has no axe violation, because no automated rule can
              decide that Tab never leaves a region. Its walkthrough is the only way to see
              the failure.
            </p>
            <p className="text-xs text-mist-500">
              Every demo is measured with the same pinned axe-core 4.14.1 bundle used for a
              live scan. A clean demo is a clean automated result, never a claim of
              conformance.
            </p>
          </div>
        </div>
      </Card>
    </div>
  );
}
