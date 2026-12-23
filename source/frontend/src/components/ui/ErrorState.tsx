import { AlertTriangle, RefreshCw } from "lucide-react";

import type { ApiError } from "@/api/client";

import { Button } from "./Button";

interface ErrorStateProps {
  error: ApiError;
  onRetry?: () => void;
  title?: string;
}

export function ErrorState({ error, onRetry, title = "Could not load this view" }: ErrorStateProps) {
  return (
    <div
      role="alert"
      className="rounded-2xl border border-critical-400/25 bg-critical-500/[0.07] px-5 py-4"
    >
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-critical-300" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold text-mist-50">{title}</h2>
          <p className="mt-1 text-sm leading-relaxed text-mist-300">{error.message}</p>
          <p className="mt-2 font-mono text-[11px] text-mist-500">
            {error.code}
            {error.requestId ? ` · request ${error.requestId}` : null}
          </p>
          {onRetry ? (
            <Button
              className="mt-3"
              size="sm"
              variant="secondary"
              onClick={onRetry}
              icon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}
            >
              Try again
            </Button>
          ) : null}
        </div>
      </div>
    </div>
  );
}
