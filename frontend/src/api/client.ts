import type {
  AuditListResponse,
  CatalogPayload,
  EvalSummary,
  EvidencePayload,
  LoginResponse,
  ReportPayload,
  RunDetail,
  RunEvent,
  UserPayload,
} from "./types";

const API_BASE = import.meta.env.VITE_API_BASE ?? "/api/v1";

let tokenProvider: () => string | null = () => null;

export function setTokenProvider(provider: () => string | null): void {
  tokenProvider = provider;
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

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const token = tokenProvider();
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
    throw new ApiError(
      envelope.error?.code ?? "REQUEST_FAILED",
      envelope.error?.message ?? `请求失败（HTTP ${response.status}）`,
      response.status,
      envelope.error?.request_id,
    );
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
  login(email: string, password: string): Promise<LoginResponse> {
    return request<LoginResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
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
