import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import { AuthProvider } from "../auth/AuthProvider";
import LoginPage from "./LoginPage";

function renderLogin() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <LoginPage />
      </AuthProvider>
    </MemoryRouter>,
  );
}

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
  });
});
