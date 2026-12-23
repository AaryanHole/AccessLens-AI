import { Component, type ErrorInfo, type ReactNode } from "react";
import { useRouteError } from "react-router-dom";

import { Button } from "@/components/ui";

interface BoundaryProps {
  children: ReactNode;
}

interface BoundaryState {
  error: Error | null;
}

export class RouteErrorBoundary extends Component<BoundaryProps, BoundaryState> {
  override state: BoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): BoundaryState {
    return { error };
  }

  override componentDidCatch(error: Error, info: ErrorInfo): void {
    // No telemetry in v1: the console is the only sink, and it stays local.
    console.error("Route render failed", error, info.componentStack);
  }

  override render(): ReactNode {
    if (this.state.error) {
      return (
        <div className="mx-auto max-w-xl px-6 py-16">
          <h1 className="text-xl font-semibold text-mist-50">This view failed to render</h1>
          <p className="mt-2 text-sm text-mist-400">
            The rest of the app is still usable. Reloading usually clears it.
          </p>
          <pre className="mt-4 overflow-x-auto rounded-xl border border-white/10 bg-ink-900/80 p-3 font-mono text-xs text-mist-400">
            {this.state.error.message}
          </pre>
          <Button className="mt-5" variant="primary" onClick={() => window.location.reload()}>
            Reload
          </Button>
        </div>
      );
    }
    return this.props.children;
  }
}

/** Router-level fallback for loader/render errors outside a React tree. */
export function RouterErrorFallback() {
  const error = useRouteError();
  const message = error instanceof Error ? error.message : "Unknown routing error.";

  return (
    <div className="mx-auto max-w-xl px-6 py-16">
      <h1 className="text-xl font-semibold text-mist-50">Something went wrong</h1>
      <p className="mt-2 text-sm text-mist-400">{message}</p>
      <Button className="mt-5" variant="primary" onClick={() => window.location.assign("/")}>
        Back to dashboard
      </Button>
    </div>
  );
}
