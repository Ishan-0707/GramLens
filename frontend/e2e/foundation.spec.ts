import { expect, test } from "@playwright/test";
import { API_BASE } from "./api-base";

test.describe("GramLens Phase 2 Authentication & Foundation E2E", () => {
  test("renders landing page and redirects unauthenticated protected routes to /login", async ({
    page,
  }) => {
    await page.goto("/");

    await expect(
      page.getByRole("heading", {
        name: /Turning Rural Data into Actionable Development Intelligence\./i,
      })
    ).toBeVisible();

    // Protected workspace route must redirect unauthenticated users to /login
    await page.goto("/app");
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByText("Sign in to GramLens")).toBeVisible();

    // Protected admin route must also redirect unauthenticated users to /login
    await page.goto("/app/admin/users");
    await expect(page).toHaveURL(/\/login$/);
  });

  test("backend enforces fail-closed authentication and rejects missing/forged JWTs", async ({
    request,
  }) => {
    const healthResp = await request.get(`${API_BASE}/health/system`);
    expect(healthResp.status()).toBe(200);
    const healthBody = await healthResp.json();
    expect(healthBody.status).toBe("ok");
    expect(healthBody.database.postgis_enabled).toBe(true);

    // Protected profile & admin routes reject missing token with 401
    const meNoAuth = await request.get(`${API_BASE}/auth/me`);
    expect(meNoAuth.status()).toBe(401);

    const adminNoAuth = await request.get(`${API_BASE}/admin/users`);
    expect(adminNoAuth.status()).toBe(401);

    // Forged JWT cannot access protected routes (401 or 503 if JWKS unconfigured — never 200)
    const forgedResp = await request.get(`${API_BASE}/auth/me`, {
      headers: { Authorization: "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJmYWtlIn0.sig" },
    });
    expect([401, 503]).toContain(forgedResp.status());
  });
});
