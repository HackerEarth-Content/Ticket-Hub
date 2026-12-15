import type { Role } from "./types";

export const ROLE_LABEL: Record<Role, string> = { super_admin: "Super admin", support: "Support", infosec: "InfoSec" };

export const canSupport = (r: Role | null | undefined) => r === "super_admin" || r === "support";
export const canInfosec = (r: Role | null | undefined) => r === "super_admin" || r === "infosec";

/** A tab's audience. "public" tabs are the org-wide dashboards (visible signed out, but InfoSec members don't load them). */
export type Audience = "public" | "support" | "infosec";

export function canSee(audience: Audience, role: Role | null | undefined): boolean {
  if (audience === "support") return canSupport(role);
  if (audience === "infosec") return canInfosec(role);
  return role !== "infosec";
}
