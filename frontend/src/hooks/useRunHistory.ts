import { useCallback, useEffect, useState } from "react";

import { api } from "../api/client";
import type { RunSummary } from "../api/types";

export interface RunHistoryState {
  runs: RunSummary[];
  loading: boolean;
  loadingMore: boolean;
  hasMore: boolean;
  error: string | null;
  refresh: () => Promise<void>;
  loadMore: () => Promise<void>;
}

interface Cursor {
  beforeCreatedAt: string;
  beforeId: string;
}

/**
 * Recent runs of the signed-in tenant with keyset pagination.
 *
 * The cursor is the composite `(created_at, id)` returned by the API, so runs
 * sharing a timestamp are neither skipped nor repeated between pages.
 */
export function useRunHistory(limit = 8): RunHistoryState {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [cursor, setCursor] = useState<Cursor | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const data = await api.listRuns({ limit });
      setRuns(data.runs);
      setCursor(
        data.next_before_created_at && data.next_before_id
          ? { beforeCreatedAt: data.next_before_created_at, beforeId: data.next_before_id }
          : null,
      );
      setError(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "历史运行加载失败");
    } finally {
      setLoading(false);
    }
  }, [limit]);

  const loadMore = useCallback(async () => {
    if (!cursor) {
      return;
    }
    setLoadingMore(true);
    try {
      const data = await api.listRuns({
        limit,
        beforeCreatedAt: cursor.beforeCreatedAt,
        beforeId: cursor.beforeId,
      });
      setRuns((current) => [...current, ...data.runs]);
      setCursor(
        data.next_before_created_at && data.next_before_id
          ? { beforeCreatedAt: data.next_before_created_at, beforeId: data.next_before_id }
          : null,
      );
      setError(null);
    } catch (caught) {
      // Keep the rows already on screen; the user can retry.
      setError(caught instanceof Error ? caught.message : "更早的运行加载失败");
    } finally {
      setLoadingMore(false);
    }
  }, [cursor, limit]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return {
    runs,
    loading,
    loadingMore,
    hasMore: cursor !== null,
    error,
    refresh,
    loadMore,
  };
}
