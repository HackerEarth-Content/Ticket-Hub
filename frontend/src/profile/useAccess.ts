import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { AccessMember, Role } from "../types";
import type { AuditEvent } from "../itTools/types";

/** Super-admin view of who has which role. Every mutation returns the fresh list, so the page is always server-truth;
 * each returns an error message (or null) for the caller to show next to the row/form that triggered it. */
export function useAccess() {
  const [members, setMembers] = useState<AccessMember[] | null>(null);
  const [log, setLog] = useState<AuditEvent[]>([]);
  const [error, setError] = useState<string | null>(null);

  const loadLog = useCallback(() => api.accessAudit().then(setLog).catch(() => undefined), []);

  useEffect(() => {
    api.accessList().then(setMembers).catch(() => setError("Couldn't load the access list. Try again in a moment."));
    void loadLog();
  }, [loadLog]);

  const run = useCallback(
    async (fn: () => Promise<AccessMember[]>): Promise<string | null> => {
      try {
        setMembers(await fn());
        void loadLog();
        return null;
      } catch (e) {
        return e instanceof Error ? e.message : "Something went wrong.";
      }
    },
    [loadLog],
  );

  return {
    members,
    log,
    error,
    add: (email: string, role: Role) => run(() => api.accessAdd(email, role)),
    setRole: (email: string, role: Role) => run(() => api.accessSetRole(email, role)),
    remove: (email: string) => run(() => api.accessRemove(email)),
  };
}
