import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { axe } from "vitest-axe";
import { describe, expect, it, vi } from "vitest";
import { classifyQuery } from "@/app/CommandPalette";
import { RequireAuth, RoleGate } from "@/app/guards";
import LoginPage, { safeNext } from "@/app/LoginPage";
import { decodeSession, hasRole, useAuthStore } from "@/store/auth";
import { fakeToken, renderPage, signIn } from "./utils";

vi.mock("@/lib/api", async (orig) => {
  const real = await orig<typeof import("@/lib/api")>();
  return { ...real, login: vi.fn(async (_b: string, u: string, p: string) => {
    if (p !== "right-password") throw new real.ApiError(401, "Invalid username or password");
    real.setToken(fakeToken("analyst", u));
    return "tok";
  }) };
});

describe("auth", () => {
  it("decodes the session and ranks roles", () => {
    const s = decodeSession(fakeToken("analyst", "ana"));
    expect(s).toMatchObject({ username: "ana", role: "analyst" });
    expect(hasRole("analyst", "viewer")).toBe(true);
    expect(hasRole("viewer", "analyst")).toBe(false);
    expect(decodeSession("garbage")).toBeNull();
  });

  it("only allows same-app redirects after login", () => {
    expect(safeNext("/cases?status=OPEN")).toBe("/cases?status=OPEN");
    expect(safeNext("//evil.example")).toBe("/");
    expect(safeNext("https://evil.example")).toBe("/");
    expect(safeNext(null)).toBe("/");
    expect(safeNext("/\\evil.example")).toBe("/");
    expect(safeNext("/\tevil")).toBe("/");
  });

  it("redirects a signed-out visitor to /login with the page to return to", () => {
    render(
      <MemoryRouter initialEntries={["/cases"]}>
        <Routes>
          <Route path="/cases" element={<RequireAuth><div>secret queue</div></RequireAuth>} />
          <Route path="/login" element={<div>login screen</div>} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByText("login screen")).toBeInTheDocument();
    expect(screen.queryByText("secret queue")).toBeNull();
  });

  it("hides analyst-only controls from viewers", () => {
    signIn("viewer");
    render(<RoleGate need="analyst" fallback={<span>view only</span>}><button>Launch</button></RoleGate>);
    expect(screen.getByText("view only")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Launch" })).toBeNull();
  });
});

describe("login page", () => {
  it("validates, shows the server error, then signs in", async () => {
    const user = userEvent.setup();
    renderPage(<LoginPage />, { path: "/login", route: "/login?next=/cases" });
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Enter your username")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Username"), "ana");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid username or password");

    await user.clear(screen.getByLabelText("Password"));
    await user.type(screen.getByLabelText("Password"), "right-password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(useAuthStore.getState().session?.username).toBe("ana"));
    expect(await screen.findByText("elsewhere")).toBeInTheDocument();   // navigated to ?next
  });

  it("explains why the previous session ended", () => {
    useAuthStore.getState().setToken(null, "expired");
    renderPage(<LoginPage />, { path: "/login", route: "/login" });
    expect(screen.getByRole("status")).toHaveTextContent("session expired");
  });

  it("has no detectable accessibility violations", async () => {
    const { container } = renderPage(<LoginPage />, { path: "/login", route: "/login" });
    expect((await axe(container)).violations).toEqual([]);
  });

  it("toggles password visibility", async () => {
    renderPage(<LoginPage />, { path: "/login", route: "/login" });
    const pw = screen.getByLabelText("Password");
    expect(pw).toHaveAttribute("type", "password");
    fireEvent.click(screen.getByRole("button", { name: "Show password" }));
    expect(pw).toHaveAttribute("type", "text");
  });
});

describe("command palette", () => {
  it("recognises pasted ids", () => {
    expect(classifyQuery("C-T20260901F00000025A1b2c3d")).toEqual({ kind: "case", id: "C-T20260901F00000025A1b2c3d" });
    expect(classifyQuery("T20260901N00001498S1e8d5e")?.kind).toBe("txn");
    expect(classifyQuery("U0001893")?.kind).toBe("account");
    expect(classifyQuery("x")).toBeNull();
    expect(classifyQuery("<script>")).toBeNull();
  });
});
