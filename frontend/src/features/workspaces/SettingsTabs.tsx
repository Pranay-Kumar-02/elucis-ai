import { NavLink } from "react-router";

import { useActiveWorkspace } from "@/features/workspaces/active";
import { cn } from "@/lib/utils";

const tabs = [
  { to: "/settings/general", label: "General" },
  { to: "/settings/members", label: "Members" },
  { to: "/settings/system", label: "System status" },
  { to: "/settings/observability", label: "Observability", ownerOnly: true },
];

/** Settings sections from D12 UI-01: General, Members (and System status); Owners also
 * see Observability (IMP-85). */
export function SettingsTabs() {
  const owner = useActiveWorkspace().active?.role === "owner";
  return (
    <nav aria-label="Settings" className="mb-6 flex gap-1 border-b">
      {tabs
        .filter((tab) => owner || !tab.ownerOnly)
        .map((tab) => (
          <NavLink
            key={tab.to}
            to={tab.to}
            className={({ isActive }) =>
              cn(
                "-mb-px border-b-2 px-3 py-2.5 text-body transition-colors",
                isActive
                  ? "border-accent font-medium text-ink"
                  : "border-transparent text-ink-3 hover:text-ink",
              )
            }
          >
            {tab.label}
          </NavLink>
        ))}
    </nav>
  );
}
