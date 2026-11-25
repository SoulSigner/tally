import { useEffect, useState } from "react";

import { api } from "../api/client";
import { TERMINAL_STATUSES, type RunDetail } from "../api/types";

export interface PollingState {
  detail: RunDetail | null;
  error: string | null;
  loading: boolean;
}

export function useRunPolling(
  runId: string | undefined,
  intervalMs = 1000,
): PollingState {
  const [state, setState] = useState<PollingState>({
    detail: null,
    error: null,
    loading: false,
  });

  useEffect(() => {
    if (!runId) {
      setState({ detail: null, error: null, loading: false });
      return;
    }
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const poll = async (): Promise<void> => {
      try {
        const detail = await api.getRun(runId);
        if (cancelled) {
          return;
        }
        setState({ detail, error: null, loading: false });
        if (!TERMINAL_STATUSES.has(detail.run.status)) {
          timer = setTimeout(poll, intervalMs);
        }
      } catch (error) {
        if (cancelled) {
          return;
        }
        setState((previous) => ({
          ...previous,
          error: error instanceof Error ? error.message : "运行状态获取失败",
          loading: false,
        }));
        timer = setTimeout(poll, intervalMs);
      }
    };

    setState((previous) => ({ ...previous, loading: true, error: null }));
    void poll();
    return () => {
      cancelled = true;
      if (timer) {
        clearTimeout(timer);
      }
    };
  }, [runId, intervalMs]);

  return state;
}
