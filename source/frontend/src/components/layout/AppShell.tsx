import { Suspense, useState } from "react";
import { Outlet } from "react-router-dom";

import { Skeleton } from "@/components/ui";
import { SystemStatusProvider } from "@/hooks/useSystemStatus";

import { RouteErrorBoundary } from "./RouteErrorBoundary";
import { Sidebar } from "./Sidebar";
import { TopBar } from "./TopBar";

function RouteLoading() {
  return (
    <div
      role="status"
      aria-live="polite"
      className="mx-auto max-w-5xl space-y-4 animate-rise"
    >
      <span className="sr-only">Loading page…</span>
      <Skeleton className="h-10 w-1/2 rounded-xl" />
      <Skeleton className="h-40 rounded-2xl" />
      <Skeleton className="h-40 rounded-2xl" />
    </div>
  );
}

export function AppShell() {
  const [navOpen, setNavOpen] = useState(false);

  return (
    <SystemStatusProvider>
      <div className="min-h-dvh">
      <a href="#main" className="skip-link">
        Skip to main content
      </a>

      <div className="flex min-h-dvh">
        <aside className="sticky top-0 hidden h-dvh w-64 shrink-0 border-r border-white/[0.06] bg-ink-900/60 backdrop-blur-lg lg:block">
          <Sidebar />
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <TopBar navOpen={navOpen} onToggleNav={() => setNavOpen((open) => !open)} />
          <div
            id="mobile-nav"
            hidden={!navOpen}
            className="max-h-[calc(100dvh-3.5rem)] overflow-y-auto border-b border-white/[0.06] bg-ink-900/95 backdrop-blur-md lg:hidden"
          >
            <Sidebar onNavigate={() => setNavOpen(false)} />
          </div>
          <main id="main" tabIndex={-1} className="flex-1 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
            <RouteErrorBoundary>
              <Suspense fallback={<RouteLoading />}>
                <Outlet />
              </Suspense>
            </RouteErrorBoundary>
          </main>
          <footer className="border-t border-white/[0.06] px-4 py-4 text-[11px] text-mist-600 sm:px-6 lg:px-8">
            AccessLens AI runs locally. Scan data never leaves this machine unless you configure a
            cloud AI provider.
          </footer>
        </div>
      </div>
    </div>
    </SystemStatusProvider>
  );
}
