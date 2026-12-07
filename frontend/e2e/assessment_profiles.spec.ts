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

test.describe("GramLens Phase 5 Assessment, Profiling & Khordha Pilot E2E", () => {
  test("redirects unauthenticated /app/assessments and /app/villages to /login", async ({
    page,
    request,
  }) => {
    await page.goto("/app/assessments");
    await expect(page).toHaveURL(/\/login$/);

    await page.goto("/app/villages");
    await expect(page).toHaveURL(/\/login$/);

    const apiResp = await request.get(`${API_BASE}/assessments/templates`);
    expect(apiResp.status()).toBe(401);
  });

  test("viewer has read-only access to Assessments & Khordha Readiness and gets 403 on mutations", async ({
    page,
    request,
  }) => {
    await signInAs(page, "viewer@e2e.gramlens.test");

    await page
      .getByRole("complementary")
      .getByRole("link", { name: "Assessments" })
      .click();
    await expect(page).toHaveURL(/\/app\/assessments$/);
    await expect(page.getByText("Infrastructure Assessment Workspace")).toBeVisible();
    await expect(page.getByRole("button", { name: /New Assessment/i })).toHaveCount(0);

    await page
      .getByRole("complementary")
      .getByRole("link", { name: "Village Profiles" })
      .click();
    await expect(page).toHaveURL(/\/app\/villages$/);
    await page.getByRole("tab", { name: "Khordha Pilot Readiness" }).click();
    await expect(page.getByText("District LGD 386")).toBeVisible();
    await expect(
      page.getByText(/No fabricated Khordha boundaries, populations, or facilities exist/i)
    ).toBeVisible();

    const tokenResp = await request.post("http://127.0.0.1:5179/auth/v1/token", {
      data: { email: "viewer@e2e.gramlens.test" },
    });
    const { access_token } = (await tokenResp.json()) as { access_token: string };
    const denyResp = await fetch(`${API_BASE}/assessments/methodology/versions`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${access_token}`,
        "content-type": "application/json",
      },
      body: JSON.stringify({ version_code: "v-deny", name: "X", description: "Y" }),
    });
    expect(denyResp.status).toBe(403);
  });

  test("planner creates facility assessment, records population, generates 7-section village & regional profiles", async ({
    page,
    request,
  }) => {
    // Seed synthetic geo & facilities using planner JWT if not already loaded
    const tokenResp = await request.post("http://127.0.0.1:5179/auth/v1/token", {
      data: { email: "planner@e2e.gramlens.test" },
    });
    const { access_token } = (await tokenResp.json()) as { access_token: string };

    const geoList = await fetch(`${API_BASE}/geo/entities?admin_level=village&include_synthetic=true`, {
      headers: { Authorization: `Bearer ${access_token}` },
    });
    const geoJson = (await geoList.json()) as { items: Array<{ id: string }> };
    if (geoJson.items.length === 0) {
      await signInAs(page, "planner@e2e.gramlens.test");
      await page.goto("/app/explore");
      await page.getByRole("button", { name: /Import Geographic Dataset/i }).click();
      await page.locator("#geo-upload-file").setInputFiles(FIXTURE_GEOJSON);
      await page.locator("#geo-mode").selectOption("commit");
      await page.getByRole("button", { name: "Validate & Import" }).click();
      await expect(page.getByText(/Batch Status:/i)).toBeVisible({ timeout: 10000 });
      await page.getByRole("button", { name: "Close", exact: true }).first().click();
    } else {
      await signInAs(page, "planner@e2e.gramlens.test");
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

    // 1. Create and submit facility assessment in UI
    await page
      .getByRole("complementary")
      .getByRole("link", { name: "Assessments" })
      .click();
    await expect(page).toHaveURL(/\/app\/assessments$/);

    await page.getByRole("button", { name: /New Assessment/i }).click();
    await expect(page.getByText(/Record Facility Condition & Readiness Assessment/i)).toBeVisible();
    await page.getByPlaceholder("Inspector remarks, operational constraints, or verification notes").fill("E2E verified inspection");
    await page.getByRole("button", { name: /Save Draft Assessment/i }).click();
    await expect(page.getByText(/Draft assessment saved/i)).toBeVisible();

    await page.getByRole("button", { name: /Submit for Review/i }).first().click();
    await expect(page.getByText(/Submitted for maker-checker review/i)).toBeVisible();

    // 2. Navigate to Village Profiles, record population baseline, generate snapshot, inspect regional rollup
    await page
      .getByRole("complementary")
      .getByRole("link", { name: "Village Profiles" })
      .click();
    await expect(page).toHaveURL(/\/app\/villages$/);

    await page.getByRole("button", { name: /Record Population/i }).click();
    await page.getByPlaceholder("e.g., District Statistical Handbook 2024").fill("E2E District Survey 2025");
    await page.getByPlaceholder("Leave empty if unavailable").first().fill("1400");
    await page.getByRole("button", { name: /Save Population Record/i }).click();
    await expect(page.getByText(/Population observation recorded/i)).toBeVisible();

    await page.getByRole("button", { name: /Generate \/ Refresh Snapshot/i }).click();
    await expect(page.getByText(/1\. Geographic Identity/i)).toBeVisible();
    await expect(page.getByText(/7\. Assessment & Profile History/i)).toBeVisible();

    await page.getByRole("tab", { name: "Regional Profiles" }).click();
    await expect(page.getByText(/Aggregated strictly from persisted child village profiles/i)).toBeVisible();
  });
});
