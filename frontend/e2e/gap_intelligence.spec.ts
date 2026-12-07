import { expect, test } from "@playwright/test";
import { API_BASE } from "./api-base";
const FIXTURE_GEOJSON = "../backend/tests/fixtures/synthetic_hierarchy.geojson";
const FIXTURE_FACILITIES_CSV = "../backend/tests/fixtures/synthetic_facilities.csv";

async function signInAs(page: import("@playwright/test").Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password").fill("e2e-test-password");
  await page
    .locator('button[type="submit"]')
    .filter({ hasText: "Sign In" })
    .click();
  await expect(page).toHaveURL(/\/app$/);
}

test.describe("GramLens Phase 7 Gap Intelligence & Developers Section E2E", () => {
  test("displays Development Team members on Landing Page and redirects unauthenticated /app/gaps", async ({
    page,
    request,
  }) => {
    await page.goto("/");
    await expect(page.getByText("Ishan Kumar Yadav")).toBeVisible();
    await expect(page.getByText("Ayushi Kesarwani")).toBeVisible();

    await page.goto("/app/gaps");
    await expect(page).toHaveURL(/\/login$/);

    const apiResp = await request.get(`${API_BASE}/gaps/dashboard`);
    expect(apiResp.status()).toBe(401);
  });

  test("viewer views Gap Intelligence & Developers read-only and receives 403 on run execution", async ({
    page,
    request,
  }) => {
    await signInAs(page, "viewer@e2e.gramlens.test");

    await page
      .getByRole("complementary")
      .getByRole("link", { name: "Development Team" })
      .click();
    await expect(page).toHaveURL(/\/app\/developers$/);
    await expect(page.getByText("Ishan Kumar Yadav")).toBeVisible();
    await expect(page.getByText("Ayushi Kesarwani")).toBeVisible();

    await page
      .getByRole("complementary")
      .getByRole("link", { name: "Gap Intelligence" })
      .click();
    await expect(page).toHaveURL(/\/app\/gaps$/);
    await expect(page.getByText("Confirmed Gaps", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: /Execute Gap Audit/i })).toHaveCount(0);

    const tokenResp = await request.post("http://127.0.0.1:5179/auth/v1/token", {
      data: { email: "viewer@e2e.gramlens.test" },
    });
    const { access_token } = (await tokenResp.json()) as { access_token: string };
    const denyRun = await fetch(`${API_BASE}/gaps/runs`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${access_token}`,
        "content-type": "application/json",
      },
      body: JSON.stringify({ include_synthetic: true }),
    });
    expect(denyRun.status).toBe(403);
  });

  test("planner executes Phase 7 gap detection, inspects evidence & MapLibre gap map", async ({
    page,
    request,
  }) => {
    const tokenResp = await request.post("http://127.0.0.1:5179/auth/v1/token", {
      data: { email: "planner@e2e.gramlens.test" },
    });
    const { access_token } = (await tokenResp.json()) as { access_token: string };

    await signInAs(page, "planner@e2e.gramlens.test");

    // Ensure synthetic geo & facilities exist
    const geoList = await fetch(`${API_BASE}/geo/entities?admin_level=village&include_synthetic=true`, {
      headers: { Authorization: `Bearer ${access_token}` },
    });
    const geoJson = (await geoList.json()) as { items: Array<{ id: string }> };
    if (geoJson.items.length === 0) {
      await page.goto("/app/explore");
      await page.getByRole("button", { name: /Import Geographic Dataset/i }).click();
      await page.locator("#geo-upload-file").setInputFiles(FIXTURE_GEOJSON);
      await page.locator("#geo-mode").selectOption("commit");
      await page.getByRole("button", { name: "Validate & Import" }).click();
      await expect(page.getByText(/Batch Status:/i)).toBeVisible({ timeout: 10000 });
      await page.getByRole("button", { name: "Close", exact: true }).first().click();
    }

    const facList = await fetch(`${API_BASE}/infrastructure/facilities?include_synthetic=true`, {
      headers: { Authorization: `Bearer ${access_token}` },
    });
    const facJson = (await facList.json()) as { items: Array<{ id: string }> };
    if (facJson.items.length === 0) {
      await page
        .getByRole("complementary")
        .getByRole("link", { name: "Infrastructure" })
        .click();
      await page.getByRole("tab", { name: "Data Import" }).click();
      await page.locator("#infra-import-file").setInputFiles(FIXTURE_FACILITIES_CSV);
      await page.getByLabel(/Mark imported records as Synthetic/i).check();
      await page.getByRole("button", { name: /Upload & Preview Validation/i }).click();
      await expect(page.getByTestId("infra-ingestion-preview")).toBeVisible({ timeout: 10000 });
      await page.getByRole("button", { name: /Commit Validated Import/i }).click();
      await expect(page.getByRole("heading", { name: /Facilities \(/ })).toBeVisible({
        timeout: 10000,
      });
    }

    await page
      .getByRole("complementary")
      .getByRole("link", { name: "Gap Intelligence" })
      .click();
    await expect(page).toHaveURL(/\/app\/gaps$/);

    await page.getByRole("button", { name: /Execute Gap Audit/i }).click();
    await expect(page.getByText(/Gap detection completed/i)).toBeVisible({ timeout: 15000 });

    // Verify regional summary table renders
    await expect(
      page.getByRole("cell", { name: /Synthetic Test Block North/i }).first()
    ).toBeVisible();

    // Inspect Village Gaps & Evidence tab
    await page.getByRole("button", { name: /Village Gaps & Evidence/i }).click();
    await expect(page.getByText(/Gap Evidence & Explainability/i)).toBeVisible();

    // Switch to Map tab & confirm MapLibre renders
    await page.getByRole("button", { name: /Interactive GIS Gap Map/i }).click();
    await expect(page.getByTestId("gramlens-map-container")).toBeVisible();
  });
});
