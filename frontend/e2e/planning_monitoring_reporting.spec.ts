import { expect, test } from "@playwright/test";
import { API_BASE } from "./api-base";

async function signInAs(
  page: import("@playwright/test").Page,
  email: string,
  password = "e2e-test-password"
) {
  await page.goto("/login");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.locator('button[type="submit"]').click();
  await expect(page).toHaveURL(/\/app$/);
}

test.describe("GramLens Phase 9 & Phase 10 Planning, Monitoring, Reporting & Role Boundaries E2E", () => {
  test("executes Phase 9 budget planning workflow from optimization to maker-checker approval", async ({
    page,
    request,
  }) => {
    const tokenResp = await request.post("http://127.0.0.1:5179/auth/v1/token", {
      data: { email: "planner@e2e.gramlens.test" },
    });
    const { access_token } = (await tokenResp.json()) as { access_token: string };
    const authHeaders = {
      Authorization: `Bearer ${access_token}`,
      "content-type": "application/json",
    };

    // Ensure at least one recommendation run exists from prior E2E fixtures or create minimal chain
    const recRunsResp = await request.get(`${API_BASE}/recommendations/runs?include_synthetic=true`, {
      headers: authHeaders,
    });
    const recRuns = (await recRunsResp.json()) as Array<{ id: string }>;
    if (recRuns.length === 0) {
      const gapRunsResp = await request.get(`${API_BASE}/gaps/runs?include_synthetic=true`, {
        headers: authHeaders,
      });
      const gapRuns = (await gapRunsResp.json()) as Array<{ id: string }>;
      if (gapRuns.length > 0) {
        await request.post(`${API_BASE}/recommendations/runs`, {
          headers: authHeaders,
          data: { gap_run_id: gapRuns[0].id, include_alternatives: true },
        });
      }
    }

    await signInAs(page, "planner@e2e.gramlens.test");
    await page.goto("/app/modules/budget-planning");
    await expect(
      page.getByRole("heading", { name: /Budget-constrained portfolio/i })
    ).toBeVisible();

    const includeSynCheckbox = page.locator("#include-synthetic-budget-runs");
    await expect(includeSynCheckbox).toBeVisible({ timeout: 10000 });
    await includeSynCheckbox.check();

    await expect(page.getByRole("spinbutton", { name: "Budget ceiling in INR" })).toBeVisible({
      timeout: 10000,
    });
    await page.getByRole("spinbutton", { name: "Budget ceiling in INR" }).fill("5000000");
    await page.getByRole("button", { name: "Optimize portfolio" }).click();
    await expect(page.getByRole("region", { name: "Optimization results" })).toBeVisible({
      timeout: 10000,
    });

    const planName = `E2E Plan ${Date.now()}`;
    await page.getByRole("textbox", { name: "Plan name" }).fill(planName);
    await page.getByRole("button", { name: "Save draft snapshot" }).click();

    await expect(page.getByText(planName)).toBeVisible({ timeout: 10000 });
    await page.getByRole("button", { name: `Edit draft ${planName}` }).click();
    await expect(page.getByText("Update draft plan snapshot")).toBeVisible();
    await page.getByRole("spinbutton", { name: "Budget ceiling in INR" }).fill("6000000");
    await page.getByRole("button", { name: "Optimize portfolio" }).click();
    await expect(page.getByRole("button", { name: "Update draft snapshot" })).toBeEnabled();
    await page.getByRole("button", { name: "Update draft snapshot" }).click();

    await page.getByRole("button", { name: "Submit for review" }).first().click();
    await expect(page.getByText("pending review").first()).toBeVisible({ timeout: 10000 });

    // Sign in as independent checker and approve
    await page.getByRole("button", { name: /E2E District Planner/i }).click();
    await page.getByRole("menuitem", { name: /Sign Out/i }).click();
    await expect(page).toHaveURL(/\/login/);
    await signInAs(page, "checker@e2e.gramlens.test");
    await page.goto("/app/modules/budget-planning");
    await expect(page.getByText(planName)).toBeVisible({ timeout: 10000 });
    await page.getByRole("button", { name: "Approve" }).first().click();
    await expect(page.getByText("approved").first()).toBeVisible({ timeout: 10000 });
  });

  test("verifies public demo login is strictly read-only in UI and backend", async ({
    page,
    request,
  }) => {
    await page.goto("/login");
    await page.getByRole("button", { name: "Explore Demo Workspace" }).click();
    await expect(page).toHaveURL(/\/app$/);

    // Monitoring and Reports render cleanly for public_demo
    await page.goto("/app/monitoring");
    await expect(page.getByRole("heading", { name: "Development Monitoring" })).toBeVisible();

    await page.goto("/app/reports");
    await expect(page.getByRole("heading", { name: "Development Reports" })).toBeVisible();
    await expect(page.getByText(/Development Report/i).first()).toBeVisible();

    // Settings disables profile mutation for public_demo
    await page.goto("/app/settings");
    await expect(
      page.getByText("Public Demo accounts are read-only. Profile changes are disabled.")
    ).toBeVisible();
    await expect(page.getByRole("button", { name: "Save Profile" })).toBeDisabled();

    // Budget planning route is blocked for public_demo (lacks planning:simulate)
    await page.goto("/app/modules/budget-planning");
    await expect(page.getByText(/Access Denied|Insufficient/i).first()).toBeVisible();

    // Backend API enforces 403 DEMO_READ_ONLY on mutations
    const demoTokenResp = await request.post("http://127.0.0.1:5179/auth/v1/token", {
      data: { email: "demo@e2e.gramlens.test" },
    });
    const { access_token: demoToken } = (await demoTokenResp.json()) as { access_token: string };
    const patchRes = await request.patch(`${API_BASE}/auth/me`, {
      headers: { Authorization: `Bearer ${demoToken}` },
      data: { full_name: "Demo Tamper" },
    });
    expect(patchRes.status()).toBe(403);
    expect((await patchRes.json()).error.code).toBe("DEMO_READ_ONLY");
  });

  test("enforces Platform Owner MFA and verifies Excel/PDF report exports", async ({
    request,
  }) => {
    const ownerNoMfaResp = await request.post("http://127.0.0.1:5179/auth/v1/token", {
      data: { email: "owner@e2e.gramlens.test", password: "no-mfa" },
    });
    const { access_token: noMfaToken } = (await ownerNoMfaResp.json()) as { access_token: string };
    const noMfaAdmin = await request.get(`${API_BASE}/admin/users`, {
      headers: { Authorization: `Bearer ${noMfaToken}` },
    });
    expect(noMfaAdmin.status()).toBe(403);
    expect((await noMfaAdmin.json()).error.code).toBe("PLATFORM_OWNER_MFA_REQUIRED");

    const ownerMfaResp = await request.post("http://127.0.0.1:5179/auth/v1/token", {
      data: { email: "owner@e2e.gramlens.test", password: "with-mfa" },
    });
    const { access_token: mfaToken } = (await ownerMfaResp.json()) as { access_token: string };
    const mfaAdmin = await request.get(`${API_BASE}/admin/users`, {
      headers: { Authorization: `Bearer ${mfaToken}` },
    });
    expect(mfaAdmin.status()).toBe(200);

    const excelResp = await request.get(`${API_BASE}/reports/district/excel`, {
      headers: { Authorization: `Bearer ${mfaToken}` },
    });
    expect(excelResp.status()).toBe(200);
    expect(excelResp.headers()["content-type"]).toContain("spreadsheetml.sheet");

    const pdfResp = await request.get(`${API_BASE}/reports/district/pdf`, {
      headers: { Authorization: `Bearer ${mfaToken}` },
    });
    expect(pdfResp.status()).toBe(200);
    expect(pdfResp.headers()["content-type"]).toContain("application/pdf");
  });

  test("executes Phase 9 multi-year development roadmap scheduling, progress tracking, comparison, and demo read-only boundaries", async ({
    page,
    request,
  }) => {
    const tokenResp = await request.post("http://127.0.0.1:5179/auth/v1/token", {
      data: { email: "planner@e2e.gramlens.test" },
    });
    const { access_token } = (await tokenResp.json()) as { access_token: string };
    const authHeaders = {
      Authorization: `Bearer ${access_token}`,
      "content-type": "application/json",
    };

    const recRunsResp = await request.get(`${API_BASE}/recommendations/runs?include_synthetic=true`, {
      headers: authHeaders,
    });
    const recRuns = (await recRunsResp.json()) as Array<{ id: string }>;
    if (recRuns.length === 0) {
      const gapRunsResp = await request.get(`${API_BASE}/gaps/runs?include_synthetic=true`, {
        headers: authHeaders,
      });
      const gapRuns = (await gapRunsResp.json()) as Array<{ id: string }>;
      if (gapRuns.length > 0) {
        await request.post(`${API_BASE}/recommendations/runs`, {
          headers: authHeaders,
          data: { gap_run_id: gapRuns[0].id, include_alternatives: true },
        });
      }
    }

    await signInAs(page, "planner@e2e.gramlens.test");
    await page.goto("/app/modules/development-roadmap");
    await expect(
      page.getByRole("heading", { name: "Multi-year development roadmap" })
    ).toBeVisible({ timeout: 10000 });

    const includeSynCheckbox = page.locator("#include-synthetic-roadmap-runs");
    await expect(includeSynCheckbox).toBeVisible({ timeout: 10000 });
    await includeSynCheckbox.check();

    // Select non-alternative projects manually from the active run
    const projectCheckboxes = page.locator(
      '.max-h-56 label:not(:has-text("Alternative:")) input[type="checkbox"]'
    );
    await expect(projectCheckboxes.first()).toBeVisible({ timeout: 10000 });
    const count = await projectCheckboxes.count();
    const pickCount = Math.min(count, 2);
    for (let i = 0; i < pickCount; i += 1) {
      await projectCheckboxes.nth(i).check();
    }

    // Supply planner-verified durations & sources for selected projects
    const monthInputs = page.locator('input[placeholder="Months"]');
    const sourceInputs = page.locator('input[placeholder="Source"]');
    await expect(monthInputs.first()).toBeVisible({ timeout: 10000 });
    for (let i = 0; i < pickCount; i += 1) {
      await monthInputs.nth(i).fill(i === 0 ? "12" : "8");
      await sourceInputs.nth(i).fill("E2E District SOR 2026");
    }

    // Configure sequential dependency when at least 2 interventions are picked
    if (pickCount >= 2) {
      await page.getByRole("button", { name: "Add dependency" }).click();
      await page.getByLabel("Roadmap predecessor 1").selectOption({ index: 1 });
      await page.getByLabel("Roadmap dependent 1").selectOption({ index: 2 });
    }

    // Preview schedule first, then persist Roadmap Scenario A
    await page.getByRole("button", { name: "Preview multi-year schedule" }).click();
    await expect(
      page.getByRole("region", { name: "Multi-year schedule preview" })
    ).toBeVisible({ timeout: 10000 });

    const roadmapA = `E2E Roadmap A ${Date.now()}`;
    await page.getByLabel("Roadmap scenario name").fill(roadmapA);
    await page.getByLabel("Roadmap budget ceiling").fill("10000000");
    await page.getByRole("button", { name: "Save roadmap scenario" }).click();
    await expect(page.locator("span.font-semibold", { hasText: roadmapA })).toBeVisible({
      timeout: 10000,
    });

    // Update implementation progress on the first persisted project and confirm persistence across reload
    await page.getByRole("button", { name: "Update progress" }).first().click();
    await page.getByLabel("Implementation status").selectOption("in_progress");
    await page.getByLabel("Progress percentage").fill("45");
    await page.getByLabel("Progress verification source").fill("E2E Field Inspection Log");
    await page.getByRole("button", { name: "Save progress update" }).click();
    await expect(page.getByText("45%").first()).toBeVisible({ timeout: 10000 });

    await page.reload();
    const roadmapOptionA = await page
      .getByLabel("Active roadmap scenario")
      .locator("option", { hasText: roadmapA })
      .getAttribute("value");
    if (roadmapOptionA) {
      await page.getByLabel("Active roadmap scenario").selectOption(roadmapOptionA);
    }
    await expect(page.locator("span.font-semibold", { hasText: roadmapA })).toBeVisible({
      timeout: 10000,
    });
    await expect(page.getByText("45%").first()).toBeVisible({ timeout: 10000 });
    await expect(page.getByText(/E2E Field Inspection Log/).first()).toBeVisible();

    // Save a second scenario & compare roadmaps
    const includeSynAfterReload = page.locator("#include-synthetic-roadmap-runs");
    await includeSynAfterReload.check();
    const reloadCheckboxes = page.locator(
      '.max-h-56 label:not(:has-text("Alternative:")) input[type="checkbox"]'
    );
    await expect(reloadCheckboxes.first()).toBeVisible({ timeout: 10000 });
    await reloadCheckboxes.first().check();
    await page.locator('input[placeholder="Months"]').first().fill("6");
    await page.locator('input[placeholder="Source"]').first().fill("E2E Phase B Estimate");

    const roadmapB = `E2E Roadmap B ${Date.now()}`;
    await page.getByLabel("Roadmap scenario name").fill(roadmapB);
    await page.getByRole("button", { name: "Save roadmap scenario" }).click();
    await expect(page.locator("span.font-semibold", { hasText: roadmapB })).toBeVisible({
      timeout: 10000,
    });

    const optionA = await page
      .getByLabel("Roadmap scenario A")
      .locator("option", { hasText: roadmapA })
      .getAttribute("value");
    const optionB = await page
      .getByLabel("Roadmap scenario B")
      .locator("option", { hasText: roadmapB })
      .getAttribute("value");
    if (optionA && optionB) {
      await page.getByLabel("Roadmap scenario A").selectOption(optionA);
      await page.getByLabel("Roadmap scenario B").selectOption(optionB);
      await page.getByRole("button", { name: "Compare roadmaps" }).click();
      await expect(page.getByText(/Budget delta/i)).toBeVisible({ timeout: 10000 });
    }

    // Verify public_demo can read roadmaps read-only in UI and backend rejects mutations with DEMO_READ_ONLY
    await page.getByRole("button", { name: /E2E District Planner/i }).click();
    await page.getByRole("menuitem", { name: /Sign Out/i }).click();
    await expect(page).toHaveURL(/\/login/);

    await page.getByRole("button", { name: "Explore Demo Workspace" }).click();
    await expect(page).toHaveURL(/\/app$/);

    await page.goto("/app/modules/development-roadmap");
    await expect(
      page.getByRole("heading", { name: "Multi-year development roadmap" })
    ).toBeVisible({ timeout: 10000 });
    await expect(page.getByText(/Read-only roadmap access/i)).toBeVisible();
    await expect(page.getByText("Multi-year schedule builder")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Update progress" })).toHaveCount(0);

    const demoTokenResp = await request.post("http://127.0.0.1:5179/auth/v1/token", {
      data: { email: "demo@e2e.gramlens.test" },
    });
    const { access_token: demoToken } = (await demoTokenResp.json()) as { access_token: string };
    const demoPreview = await request.post(`${API_BASE}/intelligence/planning/schedule/preview`, {
      headers: { Authorization: `Bearer ${demoToken}` },
      data: {
        recommendation_run_id: recRuns[0]?.id ?? "00000000-0000-0000-0000-000000000000",
        annual_budgets: [{ year: 2027, budget_inr: 500000 }],
      },
    });
    expect(demoPreview.status()).toBe(403);
    expect((await demoPreview.json()).error.code).toBe("DEMO_READ_ONLY");
  });
});
