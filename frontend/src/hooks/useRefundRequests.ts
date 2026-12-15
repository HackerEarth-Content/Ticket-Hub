import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Period, RefundRequests } from "../types";

/** Refund requests for the global period selector. Team-only: no fetch when signed out. */
export function useRefundRequests(period: Period, enabled: boolean, refreshKey = 0) {
  const [state, setState] = useState<{ loading: boolean; data: RefundRequests | null }>({
    loading: enabled,
    data: null,
  });

  const shown = useRef<string | null>(null);

  useEffect(() => {
    if (!enabled) {
      setState({ loading: false, data: null });
      return;
    }
    let cancelled = false;
    const background = shown.current === period;
    if (!background) setState((s) => ({ ...s, loading: true }));
    api
      .refundRequests(period)
      .then((data) => {
        if (cancelled) return;
        shown.current = period;
        setState({ loading: false, data });
      })
      .catch(() => !cancelled && setState((s) => ({ loading: false, data: background ? s.data : null })));
    return () => {
      cancelled = true;
    };
  }, [period, enabled, refreshKey]);

  return state;
}
