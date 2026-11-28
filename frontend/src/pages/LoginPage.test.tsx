import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "../auth/AuthProvider";
import LoginPage from "./LoginPage";

const LOGIN_PAYLOAD = {
  access_token: "tok-login",
  token_type: "bearer",
  expires_in: 1800,
  user: {
    id: "u-1",
    email: "analyst@acme.test",
    role: "analyst",
    tenant_id: "acme-retail",
    scopes: ["analysis:read"],
  },
  tenant: { id: "acme-retail" },
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname}</output>;
}

function renderLogin(initialPath = "/login") {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <LocationProbe />
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="*" element={<output>redirected</output>} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("LoginPage", () => {
  it("shows required errors when submitting an empty form", () => {
    renderLogin();
    fireEvent.click(screen.getByRole("button", { name: "登录" }));
    expect(screen.getByText("请输入邮箱")).toBeInTheDocument();
    expect(screen.getByText("请输入密码")).toBeInTheDocument();
  });

  it("rejects an invalid email", () => {
    renderLogin();
    fireEvent.change(screen.getByLabelText("邮箱"), { target: { value: "not-an-email" } });
    fireEvent.change(screen.getByLabelText("密码"), { target: { value: "12345678" } });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));
    expect(screen.getByText("邮箱格式不正确")).toBeInTheDocument();
  });

  it("rejects a password shorter than eight characters", () => {
    renderLogin();
    fireEvent.change(screen.getByLabelText("邮箱"), {
      target: { value: "analyst@acme.test" },
    });
    fireEvent.change(screen.getByLabelText("密码"), { target: { value: "123" } });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));
    expect(screen.getByText("密码至少 8 位")).toBeInTheDocument();
  });

  it("has accessible labels for both fields", () => {
    renderLogin();
    expect(screen.getByLabelText("邮箱")).toHaveAttribute("type", "email");
    expect(screen.getByLabelText("密码")).toHaveAttribute("type", "password");
    expect(screen.getByRole("group", { name: "登录角色" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "分析师" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("sends the selected login role", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(LOGIN_PAYLOAD));
    vi.stubGlobal("fetch", fetchMock);
    renderLogin();

    fireEvent.click(screen.getByRole("button", { name: "管理员" }));
    fireEvent.change(screen.getByLabelText("邮箱"), {
      target: { value: "analyst@acme.test" },
    });
    fireEvent.change(screen.getByLabelText("密码"), {
      target: { value: "tally-demo-2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));

    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("/analysis"),
    );
    const body = JSON.parse(
      String((fetchMock.mock.calls[0][1] as RequestInit).body),
    ) as { role: string };
    expect(body.role).toBe("admin");
  });

  it("navigates to the analysis page after a successful login", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(LOGIN_PAYLOAD)));
    renderLogin();

    fireEvent.change(screen.getByLabelText("邮箱"), {
      target: { value: "analyst@acme.test" },
    });
    fireEvent.change(screen.getByLabelText("密码"), {
      target: { value: "tally-demo-2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));

    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("/analysis"),
    );
  });

  it("honors a governance deep link after login", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(LOGIN_PAYLOAD)));
    renderLogin("/login?next=%2Fgovernance");

    fireEvent.change(screen.getByLabelText("邮箱"), {
      target: { value: "analyst@acme.test" },
    });
    fireEvent.change(screen.getByLabelText("密码"), {
      target: { value: "tally-demo-2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));

    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("/governance"),
    );
  });

  it("ignores an external next target", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(LOGIN_PAYLOAD)));
    renderLogin("/login?next=https%3A%2F%2Fevil.test%2Fanalysis");

    fireEvent.change(screen.getByLabelText("邮箱"), {
      target: { value: "analyst@acme.test" },
    });
    fireEvent.change(screen.getByLabelText("密码"), {
      target: { value: "tally-demo-2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));

    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("/analysis"),
    );
  });

  it("keeps the user on the form when the credentials are rejected", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse({ error: { code: "AUTH_REQUIRED", message: "bad credentials" } }, 401),
      ),
    );
    renderLogin();

    fireEvent.change(screen.getByLabelText("邮箱"), {
      target: { value: "analyst@acme.test" },
    });
    fireEvent.change(screen.getByLabelText("密码"), {
      target: { value: "wrong-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));

    expect(await screen.findByText("bad credentials")).toBeInTheDocument();
    expect(screen.getByTestId("location")).toHaveTextContent("/login");
  });
});
