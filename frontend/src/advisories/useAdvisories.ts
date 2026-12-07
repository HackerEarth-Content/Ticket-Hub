import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { Period } from "../types";
import type { Advisories, AdvisoryStatus } from "./types";

/** Advisories for the global period selector (plus every still-open one). Team-only: no fetch when signed out. */
export function useAdvisories(period: Period, enabled: boolean, refreshKey = 0) {
  const [state, setState] = useState<{ loading: boolean; data: Advisories | null; error: boolean }>({
    loading: enabled,
    data: null,
    error: false,
  });

  const load = useCallback(
    async (silent: boolean) => {
      if (!silent) setState((s) => ({ ...s, loading: true, error: false }));
      try {
        setState({ loading: false, data: await api.advisories(period), error: false });
      } catch {
        setState((s) => ({ loading: false, data: silent ? s.data : null, error: true }));
      }
    },
    [period],
  );

  useEffect(() => {
    if (!enabled) {
      setState({ loading: false, data: null, error: false });
      return;
    }
    void load(false);
  }, [load, enabled, refreshKey]);

  /** Saves the triage action, then re-reads silently so counts/ordering stay server-truth without a flash. */
  const update = useCallback(
    async (id: string, status: AdvisoryStatus, note: string) => {
      await api.updateAdvisory(id, status, note);
      await load(true);
    },
    [load],
  );

  return { ...state, update };
}
