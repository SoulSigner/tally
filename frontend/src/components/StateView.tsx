import type { ReactNode } from "react";

type StateKind = "loading" | "empty" | "error" | "blocked" | "verification_failed";

interface StateViewProps {
  kind: StateKind;
  title: string;
  message?: string;
  children?: ReactNode;
}

const KIND_CLASS: Record<StateKind, string> = {
  loading: "state state--loading",
  empty: "state state--empty",
  error: "state state--error",
  blocked: "state state--blocked",
  verification_failed: "state state--error",
};

export default function StateView({ kind, title, message, children }: StateViewProps) {
  return (
    <section className={KIND_CLASS[kind]} role={kind === "loading" ? "status" : "alert"}>
      <h2>{title}</h2>
      {message && <p>{message}</p>}
      {children}
    </section>
  );
}
