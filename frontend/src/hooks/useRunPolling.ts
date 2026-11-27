import { useEffect, useState } from "react";

import { api } from "../api/client";
import { TERMINAL_STATUSES, type RunDetail } from "../api/types";

export interface PollingState {
  detail: RunDetail | null;
  error: string | null;
  loading: boolean;
}

/** Upper bound for retry delays: a 1s base reaches 15s after four failures. */
const MAX_RETRY_DELAY_MS = 15_000;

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
    let failures = 0;

    // Switching runs must not render the previous run's stages/report.
    setState({ detail: null, error: null, loading: true });

    const schedule = (delayMs: number): void => {
      // While hidden there is no point waking up: `visibilitychange` restarts
      // polling as soon as the tab is visible again.
      if (cancelled || document.visibilityState === "hidden") {
        return;
      }
      timer = setTimeout(poll, delayMs);
    };

    const poll = async (): Promise<void> => {
      if (cancelled || document.visibilityState === "hidden") {
        return;
      }
      try {
        const detail = await api.getRun(runId);
        if (cancelled) {
          return;
        }
        failures = 0;
        setState({ detail, error: null, loading: false });
        if (!TERMINAL_STATUSES.has(detail.run.status)) {
          schedule(intervalMs);
        }
      } catch (error) {
        if (cancelled) {
          return;
        }
        failures += 1;
        setState((previous) => ({
          ...previous,
          error: error instanceof Error ? error.message : "运行状态获取失败",
          loading: false,
        }));
        schedule(Math.min(intervalMs * 2 ** failures, MAX_RETRY_DELAY_MS));
      }
    };

    const onVisibilityChange = (): void => {
      if (cancelled || document.visibilityState === "hidden") {
        return;
      }
      if (timer) {
        clearTimeout(timer);
      }
      void poll();
    };

    void poll();
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      cancelled = true;
      if (timer) {
        clearTimeout(timer);
      }
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [runId, intervalMs]);

  return state;
}
