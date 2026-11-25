export type RunStatus =
  | "QUEUED"
  | "RUNNING"
  | "PLANNING"
  | "GROUNDING"
  | "QUERY_PLANNING"
  | "COMPILING"
  | "GOVERNING"
  | "EXECUTING"
  | "ANALYZING"
  | "VERIFYING"
  | "REPORTING"
  | "COMPLETED"
  | "NEEDS_CLARIFICATION"
  | "BLOCKED"
  | "FAILED"
  | "VERIFICATION_FAILED";

export const TERMINAL_STATUSES: ReadonlySet<string> = new Set([
  "COMPLETED",
  "NEEDS_CLARIFICATION",
  "BLOCKED",
  "FAILED",
  "VERIFICATION_FAILED",
]);

export interface UserPayload {
  id: string;
  email: string;
  role: "analyst" | "admin" | string;
  tenant_id: string;
  scopes: string[];
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserPayload;
  tenant: { id: string };
}

export interface RunSummary {
  id: string;
  status: RunStatus;
  current_stage: string | null;
  last_completed_stage: string | null;
  question: string;
  period: string | null;
  locale: string;
  attempt: number;
  snapshot_id: string | null;
  rule_version: string | null;
  data_version: string | null;
  error_code: string | null;
  error_message: string | null;
  parent_run_id: string | null;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
}

export interface RunListResponse {
  runs: RunSummary[];
  next_before_created_at: string | null;
  next_before_id: string | null;
}

export interface RunEvent {
  seq: number;
  stage: string;
  event_type: string;
  status: string;
  duration_ms: number | null;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface Claim {
  claim_key: string;
  text: string;
  value_cents: number | null;
  unit: string | null;
  bucket: string | null;
  query_id: string | null;
  evidence_hash: string | null;
  verified: boolean;
}

export interface BridgeRow {
  bucket: string;
  label: string;
  amount_cents: number;
  count: number;
  owner: string;
  share_basis_points: number | null;
  share_text: string;
}

export interface VerificationCheck {
  name: string;
  status: "PASSED" | "FAILED";
  expected?: string | null;
  actual?: string | null;
  detail?: string | null;
}

export interface Verification {
  status: "PASSED" | "FAILED";
  checks: VerificationCheck[];
  residual_cents: number;
}

export interface Kpis {
  gross_bookings_cents: number;
  recognized_revenue_cents: number;
  difference_cents: number;
}

export interface DrilldownRow {
  key: string;
  label: string;
  gross_bookings_cents: number;
  order_count: number;
  share_basis_points: number;
}

export interface DrilldownPayload {
  dimension: string;
  rows: DrilldownRow[];
}

export interface RunDetail {
  run: RunSummary;
  events: RunEvent[];
  claims: Claim[];
  kpis: Kpis | null;
  bridge: BridgeRow[] | null;
  verification: Verification | null;
  report_url: string | null;
  drilldown: DrilldownPayload | null;
  links: { self: string; events: string };
}

export interface ReportPayload {
  run_id: string;
  markdown: string;
  structured: Record<string, unknown>;
  claim_refs: string[];
  rule_version: string | null;
  snapshot_id: string | null;
}

export interface EvidencePayload {
  query_key: string;
  purpose: string;
  sql: string;
  params: Record<string, unknown>;
  sql_hash: string;
  result: Record<string, unknown>[];
  result_hash: string;
  snapshot_id: string;
  cost_estimate: number | null;
  latency_ms: number | null;
  row_count: number | null;
}

export interface MetricDefinition {
  metric_id: string;
  name_zh: string;
  description: string;
  period_strategy: string;
}

export interface BucketDefinition {
  bucket: string;
  label: string;
  owner: string;
  priority: number;
  sign_rule: string;
}

export interface CatalogPayload {
  currency: string;
  rule_version: string;
  supported_periods: string[];
  metrics: MetricDefinition[];
  buckets: BucketDefinition[];
}

export interface AuditEvent {
  id: number;
  tenant_id: string;
  actor_id: string | null;
  run_id: string | null;
  action: string;
  resource: string | null;
  decision: string;
  detail: Record<string, unknown>;
  created_at: string;
  prev_hash: string | null;
  entry_hash: string | null;
}

export interface AuditListResponse {
  events: AuditEvent[];
  next_before_id: number | null;
}

export interface EvalCase {
  id: string;
  kind: string;
  status?: string;
  latency_ms?: number;
  passed: boolean;
  failures: string[];
}

export interface EvalAttackCase {
  name: string;
  expected: string;
  actual: string | null;
  intercepted: boolean;
}

export interface EvalSummary {
  available: boolean;
  generated_at: string | null;
  provider: string | null;
  dataset: { rule_version?: string; data_version?: string } | null;
  metrics: Record<string, number> | null;
  standard: { total: number | null; passed: number | null } | null;
  attacks: { total: number | null; intercepted: number | null; cases: EvalAttackCase[] } | null;
  false_positives: { query_key: string; allowed: boolean; reason: string | null }[];
  failures: EvalCase[];
}
