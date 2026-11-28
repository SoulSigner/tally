import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "../auth/AuthProvider";
import RegisterPage from "./RegisterPage";

const REGISTER_PAYLOAD = {
  access_token: "tok-register",
  token_type: "bearer",
  expires_in: 1800,
  user: {
    id: "u-new",
    email: "new@acme.test",
    role: "analyst",
    tenant_id: "acme-retail",
    scopes: ["analysis:read", "analysis:write"],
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

function renderRegister() {
  return render(
    <MemoryRouter initialEntries={["/register"]}>
      <LocationProbe />
      <AuthProvider>
        <Routes>
          <Route path="/register" element={<RegisterPage />} />
          <Route path="*" element={<output>redirected</output>} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("RegisterPage", () => {
  it("shows required errors for an empty form", () => {
    renderRegister();
    fireEvent.click(screen.getByRole("button", { name: "创建账号" }));
    expect(screen.getByText("请输入邮箱")).toBeInTheDocument();
    expect(screen.getByText("请输入密码")).toBeInTheDocument();
  });

  it("registers and enters the analysis workspace", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(REGISTER_PAYLOAD, 201));
    vi.stubGlobal("fetch", fetchMock);
    renderRegister();

    fireEvent.change(screen.getByLabelText("邮箱"), {
      target: { value: "new@acme.test" },
    });
    fireEvent.change(screen.getByLabelText("密码"), {
      target: { value: "register-demo-2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: "创建账号" }));

    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("/analysis"),
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/auth/register",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("shows the duplicate-email error and links back to login", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          { error: { code: "EMAIL_ALREADY_REGISTERED", message: "该邮箱已注册" } },
          409,
        ),
      ),
    );
    renderRegister();

    fireEvent.change(screen.getByLabelText("邮箱"), {
      target: { value: "new@acme.test" },
    });
    fireEvent.change(screen.getByLabelText("密码"), {
      target: { value: "register-demo-2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: "创建账号" }));

    expect(await screen.findByText("该邮箱已注册")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "返回登录" })).toHaveAttribute("href", "/login");
  });
});
