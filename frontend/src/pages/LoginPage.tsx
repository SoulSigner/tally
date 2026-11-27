import { useState } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";

import { useAuth } from "../auth/AuthProvider";

interface FormErrors {
  email?: string;
  password?: string;
  form?: string;
}

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const DEFAULT_LANDING = "/analysis";
const ALLOWED_NEXT_PREFIXES = ["/analysis", "/governance", "/evaluation"];

function safeNextPath(candidate: string | null): string {
  // Only in-app deep links are honored; never an absolute or protocol-relative URL.
  if (!candidate || !candidate.startsWith("/") || candidate.startsWith("//")) {
    return DEFAULT_LANDING;
  }
  const path = candidate.split(/[?#]/, 1)[0];
  const allowed = ALLOWED_NEXT_PREFIXES.some(
    (prefix) => path === prefix || path.startsWith(`${prefix}/`),
  );
  return allowed ? candidate : DEFAULT_LANDING;
}

export default function LoginPage() {
  const { token, login, notice } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const nextPath = safeNextPath(searchParams.get("next"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errors, setErrors] = useState<FormErrors>({});
  const [submitting, setSubmitting] = useState(false);

  if (token) {
    return <Navigate to={nextPath} replace />;
  }

  const validate = (): FormErrors => {
    const next: FormErrors = {};
    if (!email.trim()) {
      next.email = "请输入邮箱";
    } else if (!EMAIL_PATTERN.test(email.trim())) {
      next.email = "邮箱格式不正确";
    }
    if (!password) {
      next.password = "请输入密码";
    } else if (password.length < 8) {
      next.password = "密码至少 8 位";
    }
    return next;
  };

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    const nextErrors = validate();
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) {
      return;
    }
    setSubmitting(true);
    try {
      await login(email.trim(), password);
      navigate(nextPath, { replace: true });
    } catch (error) {
      setErrors({ form: error instanceof Error ? error.message : "登录失败，请稍后重试" });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-page">
      <section className="login-card">
        <div className="login-brand">
          <span className="brand-mark" aria-hidden="true">
            T
          </span>
          <div>
            <strong>Tally</strong>
            <p>收入对账与指标口径治理 Agent</p>
          </div>
        </div>
        <h1>登录</h1>
        <p className="muted">
          使用预置演示账号登录。租户与角色只来自 JWT，请求体不能指定租户。
        </p>
        {notice && (
          <p className="form-error" role="alert">
            {notice}
          </p>
        )}
        <form className="form" onSubmit={handleSubmit} noValidate>
          <label className="field">
            <span>邮箱</span>
            <input
              type="email"
              name="email"
              autoComplete="username"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              aria-invalid={Boolean(errors.email)}
              aria-describedby={errors.email ? "email-error" : undefined}
              placeholder="analyst@acme.test"
            />
          </label>
          {errors.email && (
            <p className="field-error" id="email-error" role="alert">
              {errors.email}
            </p>
          )}
          <label className="field">
            <span>密码</span>
            <input
              type="password"
              name="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              aria-invalid={Boolean(errors.password)}
              aria-describedby={errors.password ? "password-error" : undefined}
              placeholder="至少 8 位"
            />
          </label>
          {errors.password && (
            <p className="field-error" id="password-error" role="alert">
              {errors.password}
            </p>
          )}
          {errors.form && (
            <p className="form-error" role="alert">
              {errors.form}
            </p>
          )}
          <button type="submit" className="button button--primary button--block" disabled={submitting}>
            {submitting ? "登录中…" : "登录"}
          </button>
        </form>
        <div className="demo-hint">
          <strong>演示账号</strong>
          <ul>
            <li>
              <code>analyst@acme.test</code> / <code>tally-demo-2026</code>
            </li>
            <li>
              <code>admin@acme.test</code> / <code>tally-demo-2026</code>
            </li>
            <li>
              <code>analyst@globex.test</code> / <code>tally-demo-2026</code>
            </li>
          </ul>
        </div>
      </section>
      <aside className="login-aside">
        <h2>为什么不是“让大模型直接写 SQL”</h2>
        <ul>
          <li>LLM 只输出 AnalysisPlan / QuerySpec / 报告文本，不接触数据库。</li>
          <li>SQL 由确定性 Compiler 生成，AST Guard、只读角色与 RLS 三层拦截。</li>
          <li>独立 Verifier 用另一条 SQL 路径复算，残差必须为 0。</li>
          <li>每个数字绑定 query、evidence hash 与快照，报告可追溯。</li>
        </ul>
      </aside>
    </div>
  );
}
