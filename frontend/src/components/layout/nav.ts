import {
  Bot,
  Activity,
  Building2,
  ClipboardCheck,
  FileText,
  Inbox,
  Layers,
  LayoutDashboard,
  Lightbulb,
  ListChecks,
  Map,
  ScrollText,
  Settings,
  Target,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  label: string;
  icon: LucideIcon;
  /** Route path when the section is available; omitted while it is still being built. */
  to?: string;
  end?: boolean;
}

/**
 * Main navigation, in the order defined by D12 §2. Sections without a route are shown
 * disabled so the product structure is visible without pretending they work.
 */
export const mainNav: NavItem[] = [
  { label: "Dashboard", icon: LayoutDashboard, to: "/", end: true },
  { label: "Insights", icon: Lightbulb, to: "/insights" },
  { label: "Imports", icon: Inbox, to: "/imports" },
  { label: "Themes", icon: Layers, to: "/themes" },
  { label: "Requests", icon: ListChecks, to: "/requests" },
  { label: "Review", icon: ClipboardCheck, to: "/review" },
  { label: "Metrics", icon: Activity, to: "/metrics" },
  { label: "Priorities", icon: Target, to: "/priorities" },
  { label: "PRDs", icon: FileText, to: "/prds" },
  { label: "Roadmap", icon: Map, to: "/roadmap" },
  { label: "Reports", icon: ScrollText, to: "/reports" },
  { label: "Assistant", icon: Bot, to: "/assistant" },
];

export const footerNav: NavItem[] = [
  { label: "Workspaces", icon: Building2, to: "/workspaces" },
  { label: "Settings", icon: Settings, to: "/settings" },
];

export const UNAVAILABLE_HINT = "Available once feedback analysis is set up";
