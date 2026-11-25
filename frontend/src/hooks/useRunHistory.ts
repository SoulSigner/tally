import { useCallback, useEffect, useState } from "react";

import { api } from "../api/client";
import type { RunSummary } from "../api/types";

export interface RunHistoryState {
  runs: RunSummary[];
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
}

/** Recent runs of the signed-in tenant; refreshed after a run reaches a terminal state. */
export function useRunHistory(limit = 8): RunHistoryState {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const data = await api.listRuns({ limit });
      setRuns(data.runs);
      setError(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "历史运行加载失败");
    } finally {
      setLoading(false);
    }
  }, [limit]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { runs, loading, error, refresh };
}
