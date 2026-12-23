import {
  AlertTriangle,
  BarChart3,
  ClipboardCheck,
  FileText,
  FlaskConical,
  History,
  LayoutDashboard,
  Settings,
  Wand2,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  and?: boolean;
  end?: boolean;
  /** Roadmap phase that makes this route real. 1 = exists now. */
  phase: number;
}

export interface NavSection {
  label: string;
  items: NavItem[];
}

export const NAV_SECTIONS: NavSection[] = [
  {
    label: "Overview",
    items: [
      { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true, phase: 1 },
      { to: "/scans", label: "Scans", icon: History, phase: 2 },
      { to: "/issues", label: "Issues", icon: AlertTriangle, phase: 2 },
    ],
  },
  {
    label: "Remediation",
    items: [
      { to: "/repair", label: "AI Repair Studio", icon: Wand2, phase: 4 },
      { to: "/sandbox", label: "Repair Sandbox", icon: FlaskConical, phase: 4 },
      { to: "/manual-reviews", label: "Manual Reviews", icon: ClipboardCheck, phase: 5 },
    ],
  },
  {
    label: "Insights",
    items: [
      { to: "/analytics", label: "Analytics", icon: BarChart3, phase: 5 },
      { to: "/reports", label: "Reports", icon: FileText, phase: 5 },
    ],
  },
];

export const SETTINGS_ITEM: NavItem = {
  to: "/settings",
  label: "Settings",
  icon: Settings,
  phase: 1,
};

export const APP_VERSION = "0.1.0";

/** The phase this build actually implements. Later routes show a badge. */
export const CURRENT_PHASE = 6;

export const HONESTY_SHORT =
  "Automated checks cover part of WCAG 2.1 A/AA. They do not prove conformance.";
