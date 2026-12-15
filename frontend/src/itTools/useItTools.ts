import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { AdminInput, ItTools, ToolInput } from "./types";

/** The IT tools registry. Every mutation is followed by a silent re-read so alerts and counts stay server-truth. */
export function useItTools(refreshKey = 0) {
  const [rev, setRev] = useState(0);
  const loadedOnce = useRef(false);
  const [state, setState] = useState<{ loading: boolean; data: ItTools | null; error: boolean }>({ loading: true, data: null, error: false });

  const load = useCallback(async (silent: boolean) => {
    if (!silent) setState((s) => ({ ...s, loading: true, error: false }));
    try {
      setState({ loading: false, data: await api.itTools(), error: false });
      setRev((r) => r + 1);
      loadedOnce.current = true;
    } catch {
      setState((s) => ({ loading: false, data: silent ? s.data : null, error: true }));
    }
  }, []);

  useEffect(() => {
    void load(loadedOnce.current); // a sync landing refreshes quietly; only the first load shows a skeleton
  }, [load, refreshKey]);

  const run = useCallback(
    async (fn: () => Promise<unknown>) => {
      await fn();
      await load(true);
    },
    [load],
  );

  return {
    ...state,
    rev,
    saveTool: (id: number | null, t: ToolInput, admin: AdminInput | null) => run(() => (id === null ? api.createItTool(t, admin!) : api.updateItTool(id, t))),
    removeTool: (id: number) => run(() => api.deleteItTool(id)),
    saveAdmin: (toolId: number, adminId: number | null, a: AdminInput) =>
      run(() => (adminId === null ? api.addItToolAdmin(toolId, a) : api.updateItToolAdmin(adminId, a))),
    removeAdmin: (id: number) => run(() => api.deleteItToolAdmin(id)),
  };
}
