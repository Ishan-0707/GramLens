import { expect, test } from "@playwright/test";
import { API_BASE } from "./api-base";
const FIXTURE_GEOJSON = "../backend/tests/fixtures/synthetic_hierarchy.geojson";
const FIXTURE_FACILITIES_CSV = "../backend/tests/fixtures/synthetic_facilities.csv";
const FIXTURE_ROADS_GEOJSON = "../backend/tests/fixtures/synthetic_roads.geojson";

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

test.describe("GramLens Phase 6 GIS Accessibility & Connectivity E2E", () => {
  test("redirects unauthenticated /app/accessibility to /login and enforces API 401", async ({
    page,
    request,
  }) => {
    await page.goto("/app/accessibility");
    await expect(page).toHaveURL(/\/login$/);

    const apiResp = await request.get(`${API_BASE}/accessibility/dashboard`);
    expect(apiResp.status()).toBe(401);
  });

  test("viewer inspects accessibility overview read-only and receives 403 on upload/analysis", async ({
    page,
    request,
  }) => {
    await signInAs(page, "viewer@e2e.gramlens.test");

    await page
      .getByRole("complementary")
      .getByRole("link", { name: "Accessibility" })
      .click();
    await expect(page).toHaveURL(/\/app\/accessibility$/);
    await expect(page.getByText(/Selected Routing Architecture:/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /Run Accessibility Analysis/i })).toHaveCount(0);

    const tokenResp = await request.post("http://127.0.0.1:5179/auth/v1/token", {
      data: { email: "viewer@e2e.gramlens.test" },
    });
    const { access_token } = (await tokenResp.json()) as { access_token: string };
    const denyRun = await fetch(`${API_BASE}/accessibility/runs`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${access_token}`,
        "content-type": "application/json",
      },
      body: JSON.stringify({ travel_mode: "motorized", season_mode: "dry" }),
    });
    expect(denyRun.status).toBe(403);
  });

  test("planner uploads road network, runs accessibility analysis & calculates shortest route", async ({
    page,
    request,
  }) => {
    const tokenResp = await request.post("http://127.0.0.1:5179/auth/v1/token", {
      data: { email: "planner@e2e.gramlens.test" },
    });
    const { access_token } = (await tokenResp.json()) as { access_token: string };

    const geoList = await fetch(`${API_BASE}/geo/entities?admin_level=village&include_synthetic=true`, {
      headers: { Authorization: `Bearer ${access_token}` },
    });
    const geoJson = (await geoList.json()) as { items: Array<{ id: string }> };

    await signInAs(page, "planner@e2e.gramlens.test");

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

    // Navigate to Accessibility Workspace -> Upload synthetic road GeoJSON
    await page
      .getByRole("complementary")
      .getByRole("link", { name: "Accessibility" })
      .click();
    await expect(page).toHaveURL(/\/app\/accessibility$/);

    await page.getByRole("tab", { name: "Methodology & Networks" }).click();
    await page.locator("#road-upload-file").setInputFiles(FIXTURE_ROADS_GEOJSON);
    await page.getByPlaceholder("e.g., khordha_osm_2026").fill("e2e_syn_roads");
    await page.getByPlaceholder("e.g., Khordha Block Roads").fill("E2E Synthetic Roads");
    await page.getByLabel(/Mark uploaded road dataset as Synthetic QA Fixture/i).check();
    await page.getByRole("button", { name: /Upload & Validate Road Network/i }).click();

    await expect(page.getByText(/Valid: 4 \/ 5/i)).toBeVisible({ timeout: 10000 });

    // Run Accessibility Analysis & inspect results
    await page.getByRole("button", { name: /Run Accessibility Analysis/i }).click();
    await expect(page.getByText(/Accessibility & Service Area Run Completed/i)).toBeVisible({
      timeout: 10000,
    });

    await page.getByRole("tab", { name: "Village Accessibility" }).click();
    await expect(page.getByText(/Straight-Line Distance/i)).toBeVisible();
    await page.getByRole("button", { name: /Inspect 16-Point Traceability/i }).click();
    await expect(page.getByText(/"1_origin_location"/i)).toBeVisible();

    await page.getByRole("tab", { name: "Facility Service Areas" }).click();
    await expect(page.getByText(/Covered Villages:/i).first()).toBeVisible();

    await page.getByRole("tab", { name: "Route Calculator" }).click();
    await page.getByRole("button", { name: /Compute Route/i }).click();
    await expect(page.getByText(/Straight-Line Geodesic/i)).toBeVisible({ timeout: 10000 });
  });
});
