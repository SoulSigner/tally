import type { ReactNode } from "react";

interface AuthShellProps {
  title: string;
  children: ReactNode;
}

export default function AuthShell({ title, children }: AuthShellProps) {
  return (
    <div className="auth-page">
      <section className="auth-card">
        <h1>{title}</h1>
        {children}
      </section>
    </div>
  );
}
