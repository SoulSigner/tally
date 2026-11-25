import { Ban, Clock3, ShieldAlert, ShieldCheck } from "lucide-react";

import type { Verification } from "../api/types";

type BadgeState = "passed" | "failed" | "blocked" | "pending";

interface VerificationBadgeProps {
  verification: Verification | null;
  runStatus: string;
}

function resolveState(verification: Verification | null, runStatus: string): BadgeState {
  if (runStatus === "BLOCKED") {
    return "blocked";
  }
  if (runStatus === "VERIFICATION_FAILED" || verification?.status === "FAILED") {
    return "failed";
  }
  if (verification?.status === "PASSED") {
    return "passed";
  }
  return "pending";
}

const STATE_COPY: Record<BadgeState, { label: string; icon: typeof ShieldCheck }> = {
  passed: { label: "独立验证通过", icon: ShieldCheck },
  failed: { label: "验证失败", icon: ShieldAlert },
  blocked: { label: "查询被策略阻断", icon: Ban },
  pending: { label: "等待验证", icon: Clock3 },
};

export default function VerificationBadge({ verification, runStatus }: VerificationBadgeProps) {
  const state = resolveState(verification, runStatus);
  const copy = STATE_COPY[state];
  const Icon = copy.icon;
  const residual =
    verification?.residual_cents !== undefined ? verification.residual_cents : null;

  return (
    <div className={`verification-badge verification-badge--${state}`} role="status">
      <Icon size={18} aria-hidden="true" />
      <span>{copy.label}</span>
      {residual !== null && (
        <span className="verification-badge__detail num">残差 {residual} 分</span>
      )}
    </div>
  );
}
