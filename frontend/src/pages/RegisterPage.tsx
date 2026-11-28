import { ArrowRight, Lock, User } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";

import { useAuth } from "../auth/AuthProvider";
import AuthShell from "../components/AuthShell";

interface FormErrors {
  email?: string;
  password?: string;
  form?: string;
}

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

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

export default function RegisterPage() {
  const { token, register } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errors, setErrors] = useState<FormErrors>({});
  const [submitting, setSubmitting] = useState(false);

  if (token) {
    return <Navigate to="/analysis" replace />;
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
      await register(email.trim(), password);
      navigate("/analysis", { replace: true });
    } catch (error) {
      setErrors({ form: error instanceof Error ? error.message : "注册失败，请稍后重试" });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell title="注册页面" subtitle="创建账号后自动登录，默认加入 acme-retail">
      <form className="auth-form" onSubmit={handleSubmit} noValidate>
        <label className="auth-field">
          <User size={18} aria-hidden="true" />
          <input
            type="email"
            name="email"
            autoComplete="username"
            aria-label="邮箱"
            placeholder="设置邮箱"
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
            autoComplete="new-password"
            aria-label="密码"
            placeholder="设置密码"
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
        <button type="submit" className="auth-submit" disabled={submitting}>
          <span>创建账号</span>
          <ArrowRight size={18} aria-hidden="true" />
        </button>
      </form>
      <p className="auth-switch">
        已有账号？<Link to="/login">返回登录</Link>
      </p>
    </AuthShell>
  );
}
