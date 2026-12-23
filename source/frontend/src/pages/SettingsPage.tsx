import { RefreshCw } from "lucide-react";

import { useMeta } from "@/hooks/useSystemStatus";
import { Badge, Button, Card, ErrorState, Skeleton } from "@/components/ui";
import { PageHeader } from "@/components/layout/PageHeader";

export function SettingsPage() {
  const meta = useMeta();

  return (
    <div className="mx-auto max-w-4xl space-y-6 animate-rise">
      <PageHeader
        eyebrow="Configuration"
        title="Settings"
        description="Read-only for now. Every value below is served by the backend so this page and the API can never disagree."
        actions={
          <Button
            variant="secondary"
            onClick={meta.reload}
            disabled={meta.loading}
            icon={<RefreshCw className={meta.loading ? "h-4 w-4 animate-spin" : "h-4 w-4"} aria-hidden="true" />}
          >
            Reload
          </Button>
        }
      />

      {meta.error ? <ErrorState error={meta.error} onRetry={meta.reload} /> : null}

      {meta.data ? (
        <>
          <Card title="Build" description="Versions recorded in every future scan.">
            <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
              <div>
                <dt className="text-xs text-mist-500">App version</dt>
                <dd className="font-mono text-sm text-mist-100">{meta.data.version}</dd>
              </div>
              <div>
                <dt className="text-xs text-mist-500">API base path</dt>
                <dd className="font-mono text-sm text-mist-100">{meta.data.api_base}</dd>
              </div>
              <div>
                <dt className="text-xs text-mist-500">axe-core</dt>
                <dd className="flex items-center gap-2 font-mono text-sm text-mist-100">
                  {meta.data.axe_version}
                  <Badge tone={meta.data.axe_vendored ? "ok" : "muted"}>
                    {meta.data.axe_vendored ? "vendored" : "missing"}
                  </Badge>
                </dd>
              </div>
              <div>
                <dt className="text-xs text-mist-500">Scoring version</dt>
                <dd className="font-mono text-sm text-mist-100">{meta.data.scoring_version}</dd>
              </div>
            </dl>
          </Card>

          <Card
            title="AI providers"
            description="The offline provider is the default. A cloud key stays on the server and is never exposed to the browser."
          >
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="accent">active: {meta.data.active_provider}</Badge>
              {meta.data.providers.map((provider) => (
                <Badge key={provider} tone="neutral">
                  {provider}
                </Badge>
              ))}
            </div>
            <p className="mt-3 text-xs leading-relaxed text-mist-500">
              Provider selection is configured with <code className="font-mono">ACCESSLENS_AI_PROVIDER</code>{" "}
              in the backend environment. No key is required to run the application.
            </p>
          </Card>

          <Card title="Feature availability" description="False is a promise, not a bug.">
            <ul className="divide-y divide-white/[0.05]">
              {Object.entries(meta.data.features).map(([key, enabled]) => (
                <li key={key} className="flex items-center justify-between gap-3 py-2 first:pt-0 last:pb-0">
                  <span className="text-sm text-mist-300">{key.replaceAll("_", " ")}</span>
                  <Badge tone={enabled ? "ok" : "muted"}>{enabled ? "available" : "not built yet"}</Badge>
                </li>
              ))}
            </ul>
          </Card>

          <Card title="Limits">
            <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
              <div className="flex justify-between gap-3">
                <dt className="text-sm text-mist-500">Scan timeout</dt>
                <dd className="font-mono text-sm text-mist-100">{meta.data.limits.scan_timeout_s} s</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-sm text-mist-500">Max pages per scan</dt>
                <dd className="font-mono text-sm text-mist-100">{meta.data.limits.max_pages}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-sm text-mist-500">Concurrency</dt>
                <dd className="font-mono text-sm text-mist-100">{meta.data.limits.concurrency}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-sm text-mist-500">Queue size</dt>
                <dd className="font-mono text-sm text-mist-100">{meta.data.limits.queue_max}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-sm text-mist-500">Viewport</dt>
                <dd className="font-mono text-sm text-mist-100">
                  {meta.data.limits.viewport.width}×{meta.data.limits.viewport.height}
                </dd>
              </div>
            </dl>
          </Card>

          <Card title="Disclaimer">
            <p className="text-sm leading-relaxed text-mist-300">{meta.data.disclaimer}</p>
          </Card>
        </>
      ) : meta.loading ? (
        <div className="space-y-3">
          <Skeleton className="h-32 rounded-2xl" />
          <Skeleton className="h-24 rounded-2xl" />
        </div>
      ) : null}
    </div>
  );
}
