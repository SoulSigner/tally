import type {
  AuditListResponse,
  CatalogPayload,
  EvalSummary,
  EvidencePayload,
  LoginResponse,
  ReportPayload,
  RunDetail,
  RunEvent,
  RunListResponse,
  UserPayload,
} from "./types";

const API_BASE = import.meta.env.VITE_API_BASE ?? "/api/v1";

let authToken: string | null = null;
let unauthorizedHandler: (() => void) | null = null;

/**
 * Store the bearer token synchronously.
 *
 * `AuthProvider.login()` must call this before it updates React state: child
 * effects (for example the run-history fetch) run before the provider's own
 * effects, so an effect-only token store would let the first request go out
 * unauthenticated and get a 401.
 */
export function setAuthToken(token: string | null): void {
  authToken = token;
}

/**
 * Register the callback used when an API call returns 401.
 *
 * `AuthProvider` uses it to drop the in-memory token so the shell redirects to
 * `/login`. The login request itself opts out, otherwise a wrong password would
 * look like an expired session.
 */
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly requestId?: string;

  constructor(code: string, message: string, status: number, requestId?: string) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.requestId = requestId;
  }
}

interface ErrorEnvelope {
  error?: { code?: string; message?: string; request_id?: string };
}

interface RequestOptions {
  /** Set to false for requests whose 401 must not be treated as an expired session. */
  notifyUnauthorized?: boolean;
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  options: RequestOptions = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const token = authToken;
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!response.ok) {
    let envelope: ErrorEnvelope = {};
    try {
      envelope = (await response.json()) as ErrorEnvelope;
    } catch {
      envelope = {};
    }
    const error = new ApiError(
      envelope.error?.code ?? "REQUEST_FAILED",
      envelope.error?.message ?? `请求失败（HTTP ${response.status}）`,
      response.status,
      envelope.error?.request_id,
    );
    if (error.status === 401 && options.notifyUnauthorized !== false) {
      unauthorizedHandler?.();
    }
    throw error;
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export interface CreateRunBody {
  question: string;
  period?: string | null;
  locale?: string;
  parent_run_id?: string | null;
  clarification?: string | null;
}

export const api = {
  login(
    email: string,
    password: string,
    role?: "analyst" | "admin",
  ): Promise<LoginResponse> {
    return request<LoginResponse>(
      "/auth/login",
      {
        method: "POST",
        body: JSON.stringify({ email, password, role }),
      },
      { notifyUnauthorized: false },
    );
  },
  register(email: string, password: string): Promise<LoginResponse> {
    return request<LoginResponse>(
      "/auth/register",
      {
        method: "POST",
        body: JSON.stringify({ email, password }),
      },
      { notifyUnauthorized: false },
    );
  },
  logout(): Promise<{ status: string }> {
    return request<{ status: string }>("/auth/logout", { method: "POST" });
  },
  me(): Promise<UserPayload> {
    return request<UserPayload>("/me");
  },
  createRun(body: CreateRunBody): Promise<{ run_id: string; status: string }> {
    return request<{ run_id: string; status: string }>("/analyses", {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify(body),
    });
  },
  listRuns(
    params: { limit?: number; beforeCreatedAt?: string; beforeId?: string } = {},
  ): Promise<RunListResponse> {
    const query = new URLSearchParams();
    if (params.limit !== undefined) {
      query.set("limit", String(params.limit));
    }
    if (params.beforeCreatedAt) {
      query.set("before_created_at", params.beforeCreatedAt);
    }
    if (params.beforeId) {
      query.set("before_id", params.beforeId);
    }
    const suffix = query.toString() ? `?${query.toString()}` : "";
    return request<RunListResponse>(`/analyses${suffix}`);
  },
  getRun(runId: string): Promise<RunDetail> {
    return request<RunDetail>(`/analyses/${runId}`);
  },
  getEvents(runId: string, afterSeq = 0): Promise<{ events: RunEvent[] }> {
    return request<{ events: RunEvent[] }>(`/analyses/${runId}/events?after_seq=${afterSeq}`);
  },
  getReport(runId: string): Promise<ReportPayload> {
    return request<ReportPayload>(`/analyses/${runId}/report`);
  },
  getEvidence(runId: string, queryKey: string): Promise<EvidencePayload> {
    return request<EvidencePayload>(`/analyses/${runId}/evidence/${queryKey}`);
  },
  getCatalog(): Promise<CatalogPayload> {
    return request<CatalogPayload>("/catalog/metrics");
  },
  getAudit(limit = 20): Promise<AuditListResponse> {
    return request<AuditListResponse>(`/audit?limit=${limit}`);
  },
  getEvalSummary(): Promise<EvalSummary> {
    return request<EvalSummary>("/eval/summary");
  },
};
