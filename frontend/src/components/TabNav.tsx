import { useEffect, useRef, type CSSProperties } from "react";
import { canSee, type Audience } from "../access";
import type { Role } from "../types";

export type DashboardTab =
  | "overview"
  | "frontline"
  | "backline"
  | "customers"
  | "events"
  | "content_oncall"
  | "frontline_metrics"
  | "frontline_agents"
  | "refund_requests"
  | "advisories"
  | "it_tools"
  | "profile";

export const isDashboardTab = (v: string): v is DashboardTab => v === "profile" || TABS.some((t) => t.key === v);

/** Whether `role` may open `tab` (signed-out visitors: only the public ones). */
export function canOpen(tab: DashboardTab, role: Role | null | undefined, signedIn: boolean): boolean {
  if (tab === "profile") return signedIn;
  const audience = TABS.find((t) => t.key === tab)?.audience ?? "public";
  return (audience === "public" || signedIn) && canSee(audience, role);
}

/** Where a user lands when their current tab is closed to them. */
export const homeTab = (role: Role | null | undefined): DashboardTab => (role === "infosec" ? "advisories" : "overview");

const TABS: { key: DashboardTab; label: string; sub: string; accent: string; audience: Audience }[] = [
  { key: "overview", label: "Overview", sub: "Org-wide", accent: "var(--accent-blue)", audience: "public" },
  { key: "frontline", label: "Frontline", sub: "L1", accent: "var(--accent-aqua)", audience: "public" },
  { key: "backline", label: "Backline", sub: "L2", accent: "var(--accent-orange)", audience: "public" },
  { key: "customers", label: "Customers", sub: "By account", accent: "var(--accent-indigo)", audience: "public" },
  { key: "events", label: "Programs/Events", sub: "By event", accent: "var(--accent-yellow)", audience: "public" },
  { key: "content_oncall", label: "Slack Requests", sub: "Content/engg on-call", accent: "var(--accent-magenta)", audience: "public" },
  {
    key: "frontline_metrics",
    label: "Frontline Metric Dashboard",
    sub: "Quarterly rollup",
    accent: "var(--accent-aqua)",
    audience: "support",
  },
  {
    key: "frontline_agents",
    label: "Frontline Agents",
    sub: "Shift timings",
    accent: "var(--accent-aqua)",
    audience: "support",
  },
  {
    key: "refund_requests",
    label: "Refund requests",
    sub: "Finance auto-review",
    accent: "var(--accent-orange)",
    audience: "support",
  },
  {
    key: "advisories",
    label: "Security advisories",
    sub: "InfoSec feeds",
    accent: "var(--accent-magenta)",
    audience: "infosec",
  },
  {
    key: "it_tools",
    label: "IT tools",
    sub: "Access & licenses",
    accent: "var(--accent-indigo)",
    audience: "infosec",
  },
];

interface Props {
  active: DashboardTab;
  onChange: (tab: DashboardTab) => void;
  isLoggedIn: boolean;
  role: Role | null;
}

/** Top-level content switcher -- each tab keeps its own accent (matching the
 * section-heading colors already used inside it), so the active tab reads as
 * "which zone of the dashboard am I in" at a glance. Auth-gated tabs
 * (requiresAuth) are dropped from the nav entirely for signed-out visitors,
 * not just their content -- there's nothing team-internal to advertise. */
export function TabNav({ active, onChange, isLoggedIn, role }: Props) {
  const visibleTabs = TABS.filter((t) => canOpen(t.key, role, isLoggedIn));
  const navRef = useRef<HTMLElement>(null);
  // Keep the active tab visible when the row is scrolled (e.g. after switching via a link).
  useEffect(() => {
    navRef.current?.querySelector<HTMLElement>('[aria-selected="true"]')?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [active]);
  return (
    <nav ref={navRef} className="tab-nav" role="tablist" aria-label="Dashboard sections">
      {visibleTabs.map((t) => (
        <button
          key={t.key}
          role="tab"
          aria-selected={active === t.key}
          className={`tab-nav-item ${active === t.key ? "active" : ""}`}
          style={{ "--tab-accent": t.accent } as CSSProperties}
          onClick={() => onChange(t.key)}
        >
          <span className="tab-nav-label">{t.label}</span>
          <span className="tab-nav-sub">{t.sub}</span>
        </button>
      ))}
    </nav>
  );
}
