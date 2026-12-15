export interface ToolAlert {
  key: "expiry" | "capacity" | "owner" | "admin";
  step: string;
  level: "critical" | "warn" | "info";
  message: string;
  slack: boolean;
}

export interface ToolAdmin {
  id: number;
  name: string;
  email: string | null;
  role: string | null;
}

export interface ToolInput {
  name: string;
  department: string | null;
  owner: string | null;
  description: string | null;
  licensing: string | null;
  default_access: string | null;
  access_type: string | null;
  approver: string | null;
  vendor: string | null;
  plan: string | null;
  license_term: string | null;
  users_list_url: string | null;
  remarks: string | null;
  license_expiry: string | null; // YYYY-MM-DD
  licenses_total: number | null;
  licenses_used: number | null;
  aliases: string[];
  watch_advisories: boolean;
}

export interface ItTool extends ToolInput {
  id: number;
  updated_by: string | null;
  updated_at: string | null;
  admins: ToolAdmin[];
  alerts: ToolAlert[];
}

export interface ItTools {
  tools: ItTool[];
  summary: { total: number; critical: number; expiring: number; capacity: number; unowned: number };
}

export interface AuditEvent {
  id: number;
  at: string;
  actor: string;
  scope: string;
  entity: "tool" | "tool_admin" | "advisory";
  name: string;
  action: string;
  changes: Record<string, [unknown, unknown]>;
  note: string | null;
}

export type AdminInput = Pick<ToolAdmin, "name" | "email" | "role">;
