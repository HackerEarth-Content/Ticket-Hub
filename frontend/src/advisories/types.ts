export type AdvisoryPriority = "P0" | "P1";
export type AdvisoryStatus = "open" | "acknowledged" | "resolved";

export interface AdvisorySourceLink {
  source: string;
  name: string;
  url: string | null;
}

export interface Advisory {
  id: string;
  title: string;
  url: string | null;
  priority: AdvisoryPriority;
  reason: string | null;
  method: "rule" | "ai" | "source_tier";
  kev: boolean;
  cvss: number | null;
  epss: number | null;
  epss_percentile: number | null;
  cve_ids: string[];
  affected_tools: string[];
  sources: AdvisorySourceLink[];
  published_at: string | null;
  first_flagged_at: string;
  slack_posted_at: string | null;
  status: AdvisoryStatus;
  note: string | null;
  actioned_by: string | null;
  actioned_at: string | null;
  sla_due_at: string | null;
  overdue: boolean;
}

export interface AdvisoryFeed {
  id: string;
  name: string;
  tier: string;
  last_ok_at: string | null;
  last_item_at: string | null;
  last_error: string | null;
}

export interface Advisories {
  summary: { total: number; p0: number; p1: number; open: number; p1_recent: number; overdue: number; kev: number };
  advisories: Advisory[];
  feeds: AdvisoryFeed[];
  truncated: boolean;
}

/** Defence in depth for feed-supplied links: render only http(s) hrefs. */
export function safeUrl(u: string | null | undefined): string | null {
  try {
    const p = new URL(u ?? "");
    return p.protocol === "https:" || p.protocol === "http:" ? p.href : null;
  } catch {
    return null;
  }
}
