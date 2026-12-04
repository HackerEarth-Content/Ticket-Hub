import { useEffect, useState } from "react";
import { api } from "../api";
import type { Period, RefundRequests } from "../types";

/** Refund requests for the global period selector. Team-only: no fetch when signed out. */
export function useRefundRequests(period: Period, enabled: boolean, refreshKey = 0) {
  const [state, setState] = useState<{ loading: boolean; data: RefundRequests | null }>({
    loading: enabled,
    data: null,
  });

  useEffect(() => {
    if (!enabled) {
      setState({ loading: false, data: null });
      return;
    }
    let cancelled = false;
    setState((s) => ({ ...s, loading: true }));
    api
      .refundRequests(period)
      .then((data) => !cancelled && setState({ loading: false, data }))
      .catch(() => !cancelled && setState({ loading: false, data: null }));
    return () => {
      cancelled = true;
    };
  }, [period, enabled, refreshKey]);

  return state;
}
