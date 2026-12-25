import {
  Activity,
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
  to: string;
  end?: boolean;
}

export interface NavGroup {
  /** The group's heading; the first group has none. */
  label?: string;
  items: NavItem[];
}

/**
 * Main navigation, grouped by the work it belongs to: what the feedback says, the feedback
 * itself, and what to do about it. The Assistant opens from its button on every page, and
 * workspaces from the switcher.
 */
export const mainNav: NavGroup[] = [
  {
    items: [
      { label: "Dashboard", icon: LayoutDashboard, to: "/", end: true },
      { label: "Insights", icon: Lightbulb, to: "/insights" },
    ],
  },
  {
    label: "Feedback",
    items: [
      { label: "Imports", icon: Inbox, to: "/imports" },
      { label: "Themes", icon: Layers, to: "/themes" },
      { label: "Requests", icon: ListChecks, to: "/requests" },
      { label: "Review", icon: ClipboardCheck, to: "/review" },
      { label: "Metrics", icon: Activity, to: "/metrics" },
    ],
  },
  {
    label: "Decide",
    items: [
      { label: "Priorities", icon: Target, to: "/priorities" },
      { label: "PRDs", icon: FileText, to: "/prds" },
      { label: "Roadmap", icon: Map, to: "/roadmap" },
      { label: "Reports", icon: ScrollText, to: "/reports" },
    ],
  },
];

export const footerNav: NavItem[] = [{ label: "Settings", icon: Settings, to: "/settings" }];
