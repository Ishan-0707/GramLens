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

test.describe("GramLens Phase 8 Recommendations & Impact Simulation E2E", () => {
  test("redirects unauthenticated /app/recommendations & protects API with 401", async ({
    page,
    request,
  }) => {
    await page.goto("/app/recommendations");
    await expect(page).toHaveURL(/\/login$/);

    const apiResp = await request.get(`${API_BASE}/recommendations/dashboard`);
    expect(apiResp.status()).toBe(401);
  });

  test("planner generates recommendations, inspects insufficient cost & traceability, runs counterfactual simulation", async ({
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

    await signInAs(page, "planner@e2e.gramlens.test");

    // Ensure synthetic hierarchy & facilities exist
    const geoList = await fetch(
      `${API_BASE}/geo/entities?admin_level=village&include_synthetic=true`,
      { headers: { Authorization: `Bearer ${access_token}` } }
    );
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
      await page.goto("/app/infrastructure");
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

    // Ensure at least one Phase 7 Gap Detection Run exists
    const gapRunsResp = await fetch(`${API_BASE}/gaps/runs?include_synthetic=true`, {
      headers: { Authorization: `Bearer ${access_token}` },
    });
    const gapRuns = (await gapRunsResp.json()) as Array<{ id: string }>;
    if (gapRuns.length === 0) {
      await fetch(`${API_BASE}/gaps/runs`, {
        method: "POST",
        headers: authHeaders,
        body: JSON.stringify({ include_synthetic: true }),
      });
    }

    // Navigate to Recommendations via sidebar
    await page
      .getByRole("complementary")
      .getByRole("link", { name: "Recommendations" })
      .click();
    await expect(page).toHaveURL(/\/app\/recommendations$/);
    await expect(
      page.getByRole("heading", { name: /Development Recommendations & Impact Simulation/i })
    ).toBeVisible();

    // Generate Recommendation Run
    await page.getByRole("button", { name: /Generate Recommendation Run/i }).click();
    await expect(page.getByText(/Recommendations generated/i)).toBeVisible({ timeout: 10000 });

    // Switch to Candidate Interventions tab & verify Insufficient Cost Data honesty in table
    await page.getByRole("button", { name: /Candidate Interventions/i }).click();
    await expect(page.locator("tbody").getByText(/Insufficient Cost Data/i).first()).toBeVisible({
      timeout: 10000,
    });

    // Click first row to inspect 10-point traceability & cost breakdown
    await page.locator("tbody tr").first().click();
    await expect(page.getByText(/Insufficient Cost Data — Not Fabricated/i)).toBeVisible();

    // Select an eligible intervention checkbox if present & execute simulation
    const simCheckboxes = page.locator('tbody input[type="checkbox"]:not([disabled])');
    const cbCount = await simCheckboxes.count();
    if (cbCount > 0) {
      await simCheckboxes.first().check();
      await page.getByRole("button", { name: /Simulate Selected/i }).click();
      await expect(page.getByRole("button", { name: /Execute Counterfactual Simulation/i })).toBeVisible();
      await page.getByRole("button", { name: /Execute Counterfactual Simulation/i }).click();
      await expect(page.getByText(/SIMULATED OUTCOME/i).first()).toBeVisible({ timeout: 10000 });
    }

    // Open Proposed Overlay Map tab and verify MapLibre container renders cleanly
    await page.getByRole("button", { name: /Proposed Overlay Map/i }).click();
    await expect(page.getByTestId("gramlens-map-container")).toBeVisible();
  });
});
