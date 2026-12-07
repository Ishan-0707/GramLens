import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "@/components/layout/AppShell";
import { Toaster } from "@/components/ui/toaster";
import { AuthProvider, type AuthContextValue } from "@/contexts/AuthContext";
import { DashboardPage } from "@/features/dashboard/DashboardPage";
import { BudgetPlanningPage } from "@/features/planning/BudgetPlanningPage";
import { PlannedModulePage } from "@/features/modules/PlannedModulePage";
import { ProtectedRoute } from "@/routes/ProtectedRoute";
import type { AuthenticatedUser, SystemStatusResponse } from "@/types/api";

function makeUser(roleName: string, permissions: string[], status: "active" | "suspended" = "active"): AuthenticatedUser {
  return {
    id: "user-1",
    supabase_user_id: "supa-1",
    email: "planner@gramlens.test",
    full_name: "Asha Devi",
    phone: null,
    designation: "Planner",
    account_status: status,
    assigned_region_code: null,
    organization: null,
    roles: [
      {
        id: "role-1",
        name: roleName,
        display_name: roleName === "state_admin" ? "State Policy Admin" : "Viewer",
        description: "Test role",
        hierarchy_level: roleName === "state_admin" ? 80 : 10,
      },
    ],
    permissions,
    last_login_at: null,
    created_at: "2026-12-03T00:00:00Z",
    updated_at: "2026-12-03T00:00:00Z",
  };
}

function renderAuthenticatedApp(
  initialRoute = "/app",
  userOverride: AuthenticatedUser | null = makeUser("viewer", ["workspace:read", "profile:read"])
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });

  const testAuth: Partial<AuthContextValue> = {
    user: userOverride,
    accessToken: userOverride ? "test-jwt-token" : null,
    isAuthenticated: Boolean(userOverride && userOverride.account_status === "active"),
    isLoading: false,
    hasPermission: (perm: string) => Boolean(userOverride?.permissions.includes(perm)),
    hasAnyRole: (roles: string[]) => Boolean(userOverride?.roles.some((r) => roles.includes(r.name))),
  };

  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider testOverrides={testAuth}>
        <MemoryRouter initialEntries={[initialRoute]}>
          <Routes>
            <Route path="/login" element={<div>Login Route Redirect Target</div>} />
            <Route element={<ProtectedRoute />}>
              <Route path="/app" element={<AppShell />}>
                <Route index element={<DashboardPage />} />
                <Route path="villages" element={<HistoryTestPage label="Village Profiles Route" />} />
                <Route
                  path="infrastructure"
                  element={<HistoryTestPage label="Infrastructure Route" />}
                />
                <Route element={<ProtectedRoute requiredPermissions={["planning:simulate"]} />}>
                  <Route path="modules/budget-planning" element={<BudgetPlanningPage />} />
                </Route>
                <Route path="modules/:slug" element={<PlannedModulePage />} />
                <Route element={<ProtectedRoute requiredPermissions={["users:read"]} />}>
                  <Route path="admin/users" element={<div>Admin Users Page</div>} />
                </Route>
              </Route>
            </Route>
          </Routes>
        </MemoryRouter>
        <Toaster />
      </AuthProvider>
    </QueryClientProvider>
  );
}

function HistoryTestPage({ label }: { label: string }) {
  const navigate = useNavigate();

  return (
    <div>
      <h2>{label}</h2>
      <button type="button" onClick={() => navigate(-1)}>
        Test browser back
      </button>
      <button type="button" onClick={() => navigate(1)}>
        Test browser forward
      </button>
    </div>
  );
}

describe("DashboardPage, AppShell & ProtectedRoute Integration", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("displays loading state then live PostGIS and FastAPI status for authenticated user", async () => {
    const mockPayload: SystemStatusResponse = {
      status: "ok",
      service: "GramLens API",
      version: "0.2.0-phase2",
      phase: "Phase 2 — Authentication, Users & Administrative Workspaces",
      pilot_district_status: "One-district pilot (District & State: NOT DECIDED)",
      database: {
        status: "healthy",
        database_connected: true,
        postgis_enabled: true,
        postgis_version: "3.4.3",
        foundation_schema_ready: true,
        message: "PostgreSQL and PostGIS foundation are healthy.",
        timestamp: "2026-12-03T00:00:00Z",
      },
      auth_boundary: {
        provider: "supabase_auth",
        phase_status: "active",
        auth_enabled: true,
        enforcement_layer: "fastapi_server_side_rbac",
      },
      modules: [
        {
          key: "auth",
          name: "Authentication & Workspaces",
          intelligence_level: "foundation",
          target_phase: 2,
          status: "active",
        },
        {
          key: "optimization",
          name: "Budget Optimization & Roadmap",
          intelligence_level: "investment",
          target_phase: 9,
          status: "partially_complete",
        },
      ],
      timestamp: "2026-12-03T00:00:00Z",
    };

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(mockPayload), {
        status: 200,
        headers: { "content-type": "application/json" },
      })
    );

    renderAuthenticatedApp();
    expect(screen.getByRole("status", { name: /Loading content/i })).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("API & PostGIS Ready")).toBeInTheDocument();
    });
    expect(screen.getByText(/Welcome to the GramLens Workspace, Asha Devi/i)).toBeInTheDocument();
    expect(screen.getByText("0.2.0-phase2")).toBeInTheDocument();
    expect(screen.getByText(/No Village or Infrastructure Datasets Loaded Yet/i)).toBeInTheDocument();
    expect(screen.getByText("Partially Complete")).toBeInTheDocument();
    // Viewer should not see User Management in role-aware sidebar
    expect(screen.queryByText("User Management")).not.toBeInTheDocument();
  });

  it("shows Admin links for state_admin and hides them for viewer", () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Offline"));
    renderAuthenticatedApp(
      "/app",
      makeUser("state_admin", ["workspace:read", "users:read", "orgs:read", "audit:read"])
    );
    expect(screen.getByText("User Management")).toBeInTheDocument();
    expect(screen.getByText("Organizations")).toBeInTheDocument();
    expect(screen.getByText("Audit Logs")).toBeInTheDocument();
  });

  it("redirects unauthenticated visitors to login and blocks suspended or unauthorized users", () => {
    renderAuthenticatedApp("/app", null);
    expect(screen.getByText("Login Route Redirect Target")).toBeInTheDocument();

    renderAuthenticatedApp(
      "/app",
      makeUser("viewer", ["workspace:read"], "suspended")
    );
    expect(screen.getByText("Account Access Restricted")).toBeInTheDocument();

    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Offline"));
    renderAuthenticatedApp(
      "/app/admin/users",
      makeUser("viewer", ["workspace:read"], "active")
    );
    expect(screen.getByText("Access Denied")).toBeInTheDocument();
  });

  it("renders clear error alert when backend is unreachable", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    renderAuthenticatedApp();

    await waitFor(
      () => {
        expect(screen.getByRole("alert")).toBeInTheDocument();
      },
      { timeout: 3000 }
    );
    expect(screen.getByText(/Backend API Unreachable/i)).toBeInTheDocument();
    expect(screen.getByText("API Offline")).toBeInTheDocument();
  });

  it("protects budget optimization behind the planning permission", () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    renderAuthenticatedApp("/app/modules/budget-planning");
    expect(screen.getByText("Access Denied")).toBeInTheDocument();
  });

  it("keeps workspace scrolling separate and resets nested scroll on route and history changes", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Offline"));
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    renderAuthenticatedApp(
      "/app/villages",
      makeUser("viewer", ["workspace:read", "profile:read", "assessment:read", "infra:read"])
    );

    const shell = document.querySelector(".gl-app-shell");
    const workspaceMain = document.querySelector("main");
    expect(shell).toHaveClass("overflow-hidden");
    expect(workspaceMain).toHaveClass("overflow-y-auto", "min-h-0");
    expect(screen.getByText("Village Profiles Route")).toBeInTheDocument();

    const nestedScrollRegion = document.createElement("div");
    nestedScrollRegion.style.overflowY = "auto";
    const nestedContent = document.createElement("div");
    nestedContent.style.height = "500px";
    nestedScrollRegion.appendChild(nestedContent);
    workspaceMain!.appendChild(nestedScrollRegion);
    workspaceMain!.scrollTop = 320;
    nestedScrollRegion.scrollTop = 160;

    fireEvent.click(screen.getByRole("link", { name: /Infrastructure/ }));
    expect(await screen.findByText("Infrastructure Route")).toBeInTheDocument();
    expect(workspaceMain!.scrollTop).toBe(0);
    expect(nestedScrollRegion.scrollTop).toBe(0);

    workspaceMain!.scrollTop = 260;
    fireEvent.click(screen.getByRole("button", { name: "Test browser back" }));
    expect(await screen.findByText("Village Profiles Route")).toBeInTheDocument();
    expect(workspaceMain!.scrollTop).toBe(0);

    fireEvent.click(screen.getByRole("button", { name: "Test browser forward" }));
    expect(await screen.findByText("Infrastructure Route")).toBeInTheDocument();
    expect(workspaceMain!.scrollTop).toBe(0);
  });
});
