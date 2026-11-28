import { ArrowRight, Lock, ShieldCheck, User } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";

import { useAuth } from "../auth/AuthProvider";
import AuthShell from "../components/AuthShell";

type LoginRole = "analyst" | "admin";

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

function validate(email: string, password: string): FormErrors {
  const errors: FormErrors = {};
  if (!email.trim()) {
    errors.email = "请输入邮箱";
  } else if (!EMAIL_PATTERN.test(email.trim())) {
    errors.email = "邮箱格式不正确";
  }
  if (!password) {
    errors.password = "请输入密码";
  } else if (password.length < 8) {
    errors.password = "密码至少 8 位";
  }
  return errors;
}

export default function LoginPage() {
  const { token, login, notice } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const nextPath = safeNextPath(searchParams.get("next"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<LoginRole>("analyst");
  const [errors, setErrors] = useState<FormErrors>({});
  const [submitting, setSubmitting] = useState(false);

  if (token) {
    return <Navigate to={nextPath} replace />;
  }

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    const nextErrors = validate(email, password);
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) {
      return;
    }
    setSubmitting(true);
    try {
      await login(email.trim(), password, role);
      navigate(nextPath, { replace: true });
    } catch (error) {
      setErrors({ form: error instanceof Error ? error.message : "登录失败，请稍后重试" });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell title="登录页面" subtitle="输入账号和密码继续">
      {notice && (
        <p className="auth-error" role="alert">
          {notice}
        </p>
      )}
      <form className="auth-form" onSubmit={handleSubmit} noValidate>
        <div className="auth-role" role="group" aria-label="登录角色">
          <button
            type="button"
            className={`auth-role__option${role === "analyst" ? " is-active" : ""}`}
            aria-pressed={role === "analyst"}
            onClick={() => setRole("analyst")}
          >
            <User size={15} aria-hidden="true" />
            分析师
          </button>
          <button
            type="button"
            className={`auth-role__option${role === "admin" ? " is-active" : ""}`}
            aria-pressed={role === "admin"}
            onClick={() => setRole("admin")}
          >
            <ShieldCheck size={15} aria-hidden="true" />
            管理员
          </button>
        </div>
        <label className="auth-field">
          <User size={18} aria-hidden="true" />
          <input
            type="email"
            name="email"
            autoComplete="username"
            aria-label="邮箱"
            placeholder="邮箱"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </label>
        {errors.email && (
          <p className="auth-error" role="alert">
            {errors.email}
          </p>
        )}
        <label className="auth-field">
          <Lock size={18} aria-hidden="true" />
          <input
            type="password"
            name="password"
            autoComplete="current-password"
            aria-label="密码"
            placeholder="密码"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>
        {errors.password && (
          <p className="auth-error" role="alert">
            {errors.password}
          </p>
        )}
        {errors.form && (
          <p className="auth-error" role="alert">
            {errors.form}
          </p>
        )}
        <button
          type="submit"
          className="auth-submit"
          aria-label="登录"
          disabled={submitting}
        >
          <span>登录</span>
          <ArrowRight size={18} aria-hidden="true" />
        </button>
      </form>
      <p className="auth-switch">
        还没有账号？<Link to="/register">创建账号</Link>
      </p>
    </AuthShell>
  );
}
