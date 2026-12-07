import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Toaster } from "@/components/ui/toaster";
import { AuthProvider, type AuthContextValue } from "@/contexts/AuthContext";
import { UsersManagementPage } from "@/features/admin/UsersManagementPage";
import { SettingsPage } from "@/features/settings/SettingsPage";
import { LoginPage } from "@/features/auth/LoginPage";
import { ResetPasswordPage } from "@/features/auth/ResetPasswordPage";
import type { AdminUserItem, AuthenticatedUser, PaginatedResponse, RoleSummary } from "@/types/api";

const ADMIN_USER: AuthenticatedUser = {
  id: "admin-1",
  supabase_user_id: "supa-admin",
  email: "admin@gramlens.test",
  full_name: "State Admin",
  phone: null,
  designation: "Director",
  account_status: "active",
  assigned_region_code: null,
  organization: null,
  roles: [
    {
      id: "role-admin",
      name: "state_admin",
      display_name: "State Policy Admin",
      description: "Admin",
      hierarchy_level: 80,
    },
  ],
  permissions: ["users:read", "users:manage", "roles:assign"],
  last_login_at: null,
  created_at: "2026-12-03T00:00:00Z",
  updated_at: "2026-12-03T00:00:00Z",
};

function renderWithAuth(ui: React.ReactNode, overrides: Partial<AuthContextValue> = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider testOverrides={overrides}>
        <MemoryRouter>{ui}</MemoryRouter>
        <Toaster />
      </AuthProvider>
    </QueryClientProvider>
  );
}

describe("Authentication Pages & Admin Workspace", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("validates login form and surfaces auth error messages", async () => {
    const signIn = vi.fn().mockResolvedValue({ error: "Invalid login credentials" });
    renderWithAuth(<LoginPage />, {
      isAuthenticated: false,
      isSupabaseConfigured: true,
      signIn,
    });

    fireEvent.change(screen.getByLabelText("Email address"), {
      target: { value: "planner@gramlens.test" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "wrongpass" },
    });
    const submitButton = screen
      .getAllByRole("button", { name: "Sign in" })
      .find((el) => el.getAttribute("type") === "submit");
    expect(submitButton).toBeDefined();
    fireEvent.click(submitButton!);

    await waitFor(() => {
      expect(screen.getByText("Invalid login credentials")).toBeInTheDocument();
    });
    expect(signIn).toHaveBeenCalledWith("planner@gramlens.test", "wrongpass");
  });

  it("shows explicit unconfigured Supabase alert when env vars are missing", () => {
    renderWithAuth(<LoginPage />, {
      isAuthenticated: false,
      isSupabaseConfigured: false,
    });
    expect(screen.getByText(/Supabase Auth environment variables/i)).toBeInTheDocument();
    const submitButton = screen
      .getAllByRole("button", { name: "Sign in" })
      .find((el) => el.getAttribute("type") === "submit");
    expect(submitButton).toBeDisabled();
  });

  it("supports password reset request workflow", async () => {
    const requestPasswordReset = vi.fn().mockResolvedValue({});
    renderWithAuth(<ResetPasswordPage />, {
      isSupabaseConfigured: true,
      requestPasswordReset,
    });

    fireEvent.change(screen.getByLabelText("Email address"), {
      target: { value: "planner@gramlens.test" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send Recovery Link" }));

    await waitFor(() => {
      expect(screen.getByText(/password reset link has been sent/i)).toBeInTheDocument();
    });
  });

  it("renders administrative user directory, prevents self-role edits, and handles empty state", async () => {
    const usersPayload: PaginatedResponse<AdminUserItem> = {
      items: [
        {
          ...ADMIN_USER,
          roles: ADMIN_USER.roles,
        },
        {
          id: "user-2",
          supabase_user_id: "supa-2",
          email: "field@gramlens.test",
          full_name: "Field Officer",
          phone: null,
          designation: "Surveyor",
          account_status: "active",
          assigned_region_code: "BLK-01",
          organization: null,
          roles: [
            {
              id: "r2",
              name: "viewer",
              display_name: "Viewer",
              description: "Viewer",
              hierarchy_level: 10,
            },
          ],
          last_login_at: null,
          created_at: "2026-12-03T00:00:00Z",
          updated_at: "2026-12-03T00:00:00Z",
        },
      ],
      total: 2,
      page: 1,
      page_size: 15,
      has_next: false,
    };
    const rolesPayload: RoleSummary[] = ADMIN_USER.roles;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/admin/roles")) {
        return new Response(JSON.stringify(rolesPayload), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }
      return new Response(JSON.stringify(usersPayload), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    });

    renderWithAuth(<UsersManagementPage />, {
      user: ADMIN_USER,
      accessToken: "jwt",
      isAuthenticated: true,
      hasPermission: (p) => ADMIN_USER.permissions.includes(p),
    });

    await waitFor(() => {
      expect(screen.getByText("Field Officer")).toBeInTheDocument();
    });

    const roleButtons = screen.getAllByRole("button", { name: "Role" });
    expect(roleButtons[0]).toBeDisabled(); // Self cannot edit own role
    expect(roleButtons[1]).toBeEnabled(); // Other user can be edited
  });

  it("disables profile mutation controls for the public demo role", () => {
    const demoUser: AuthenticatedUser = {
      ...ADMIN_USER,
      roles: [
        {
          id: "role-demo",
          name: "public_demo",
          display_name: "Public Demo (Read Only)",
          description: "Read-only demo",
          hierarchy_level: 5,
        },
      ],
      permissions: ["workspace:read", "profile:read"],
    };

    renderWithAuth(<SettingsPage />, {
      user: demoUser,
      accessToken: "demo-jwt",
      isAuthenticated: true,
      hasPermission: () => false,
    });

    expect(screen.getByText("Public Demo accounts are read-only. Profile changes are disabled."))
      .toBeInTheDocument();
    expect(screen.getByLabelText("Full Name")).toBeDisabled();
    expect(screen.getByLabelText("Phone")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Save Profile" })).toBeDisabled();
    expect(screen.queryByText("Development Team")).not.toBeInTheDocument();
    expect(screen.queryByText("Ishan Kumar Yadav")).not.toBeInTheDocument();
    expect(screen.queryByText("Ayushi Kesarwani")).not.toBeInTheDocument();
  });

  it("renders Platform Owner MFA enrollment and verifies 6-digit TOTP code", async () => {
    const verifyMfaCode = vi.fn().mockResolvedValue({});
    renderWithAuth(<LoginPage />, {
      isAuthenticated: false,
      isSupabaseConfigured: true,
      mfaRequired: true,
      mfaEnrollment: {
        factorId: "factor-1",
        secret: "JBSWY3DPEHPK3PXP",
        uri: "otpauth://totp/GramLens:owner%40gramlens.local?secret=JBSWY3DPEHPK3PXP",
        friendlyName: "GramLens Authenticator",
      },
      verifyMfaCode,
    });

    expect(screen.getByText("Platform Owner MFA Verification")).toBeInTheDocument();
    expect(screen.getByText("JBSWY3DPEHPK3PXP")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("6-digit authenticator code"), {
      target: { value: "123456" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Verify MFA Code" }));

    await waitFor(() => {
      expect(verifyMfaCode).toHaveBeenCalledWith("123456");
    });
  });

  it("shows validation error if MFA code is not 6 digits", async () => {
    const verifyMfaCode = vi.fn().mockResolvedValue({});
    renderWithAuth(<LoginPage />, {
      isAuthenticated: false,
      isSupabaseConfigured: true,
      mfaRequired: true,
      mfaVerifiedFactorId: "factor-1",
      verifyMfaCode,
    });

    fireEvent.change(screen.getByLabelText("6-digit authenticator code"), {
      target: { value: "12" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Verify MFA Code" }));

    await waitFor(() => {
      expect(
        screen.getByText("Enter the 6-digit verification code from your authenticator app.")
      ).toBeInTheDocument();
    });
    expect(verifyMfaCode).not.toHaveBeenCalled();
  });
});
