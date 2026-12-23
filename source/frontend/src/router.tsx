import { lazy } from "react";
import { createBrowserRouter } from "react-router-dom";

import { App } from "./App";
import { RouterErrorFallback } from "./components/layout/RouteErrorBoundary";

// Route-level code splitting: each page and its heavy dependencies load on
// demand, so the first paint does not download the scanner, charts, sandbox
// preview or demo catalogue code.
const DashboardPage = lazy(() =>
  import("./pages/DashboardPage").then((module) => ({ default: module.DashboardPage })),
);
const ScannerPage = lazy(() =>
  import("./pages/ScannerPage").then((module) => ({ default: module.ScannerPage })),
);
const ScanHistoryPage = lazy(() =>
  import("./pages/ScanHistoryPage").then((module) => ({ default: module.ScanHistoryPage })),
);
const ScanDetailPage = lazy(() =>
  import("./pages/ScanDetailPage").then((module) => ({ default: module.ScanDetailPage })),
);
const IssueDetailPage = lazy(() =>
  import("./pages/IssueDetailPage").then((module) => ({ default: module.IssueDetailPage })),
);
const IssuesPage = lazy(() =>
  import("./pages/IssuesPage").then((module) => ({ default: module.IssuesPage })),
);
const RepairStudioPage = lazy(() =>
  import("./pages/RepairStudioPage").then((module) => ({ default: module.RepairStudioPage })),
);
const SandboxPage = lazy(() =>
  import("./pages/SandboxPage").then((module) => ({ default: module.SandboxPage })),
);
const ManualReviewsPage = lazy(() =>
  import("./pages/ManualReviewsPage").then((module) => ({ default: module.ManualReviewsPage })),
);
const AnalyticsPage = lazy(() =>
  import("./pages/AnalyticsPage").then((module) => ({ default: module.AnalyticsPage })),
);
const SimulatorPage = lazy(() =>
  import("./pages/SimulatorPage").then((module) => ({ default: module.SimulatorPage })),
);
const ReportsPage = lazy(() =>
  import("./pages/ReportsPage").then((module) => ({ default: module.ReportsPage })),
);
const SettingsPage = lazy(() =>
  import("./pages/SettingsPage").then((module) => ({ default: module.SettingsPage })),
);
const NotFoundPage = lazy(() =>
  import("./pages/NotFoundPage").then((module) => ({ default: module.NotFoundPage })),
);

export const router = createBrowserRouter([
  {
    path: "/",
    element: <App />,
    errorElement: <RouterErrorFallback />,
    children: [
      { index: true, element: <DashboardPage /> },
      { path: "scan", element: <ScannerPage /> },
      { path: "scans", element: <ScanHistoryPage /> },
      { path: "scans/:scanId", element: <ScanDetailPage /> },
      { path: "issues", element: <IssuesPage /> },
      { path: "issues/:issueId", element: <IssueDetailPage /> },
      { path: "repair", element: <RepairStudioPage /> },
      { path: "sandbox", element: <SandboxPage /> },
      { path: "manual-reviews", element: <ManualReviewsPage /> },
      { path: "analytics", element: <AnalyticsPage /> },
      { path: "simulator", element: <SimulatorPage /> },
      { path: "reports", element: <ReportsPage /> },
      { path: "settings", element: <SettingsPage /> },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
]);
