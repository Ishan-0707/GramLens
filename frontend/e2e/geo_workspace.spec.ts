import { expect, test } from "@playwright/test";
import { API_BASE } from "./api-base";
const FIXTURE_GEOJSON = "../backend/tests/fixtures/synthetic_hierarchy.geojson";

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

test.describe("GramLens Phase 3 Geographic Intelligence E2E", () => {
  test("redirects unauthenticated /app/explore to /login and blocks unauthenticated geo endpoints", async ({
    page,
    request,
  }) => {
    await page.goto("/app/explore");
    await expect(page).toHaveURL(/\/login$/);

    const statusResp = await request.get(`${API_BASE}/geo/status`);
    expect(statusResp.status()).toBe(401);

    const entitiesResp = await request.get(`${API_BASE}/geo/entities`);
    expect(entitiesResp.status()).toBe(401);
  });

  test("viewer sees empty pilot state and cannot access or perform geographic ingestion", async ({
    page,
    request,
  }) => {
    // Only execute full login flow when E2E Supabase mock URL is wired
    await signInAs(page, "viewer@e2e.gramlens.test");

    await page
      .getByRole("complementary")
      .getByRole("link", { name: "Geographic Intelligence" })
      .click();
    await expect(page).toHaveURL(/\/app\/explore$/);

    // Map container & basemap configuration banner render
    await expect(page.getByTestId("gramlens-map-container")).toBeVisible();
    await expect(page.getByText(/Pilot District: KHORDHA_ODISHA_PENDING_DATA/i)).toBeVisible();
    await expect(page.getByText("Awaiting Pilot District Data")).toBeVisible();
    await expect(
      page.getByText(/Real Khordha boundaries have not yet been imported/i)
    ).toBeVisible();

    // Viewer must NOT see ingestion upload button
    await expect(
      page.getByRole("button", { name: /Import Geographic Dataset/i })
    ).toHaveCount(0);

    // Verify backend API also blocks viewer ingestion with 403
    const tokenResp = await request.post("http://127.0.0.1:5179/auth/v1/token", {
      data: { email: "viewer@e2e.gramlens.test" },
    });
    const { access_token } = (await tokenResp.json()) as { access_token: string };
    const form = new FormData();
    form.append("data_source_code", "synthetic_test_fixture");
    form.append(
      "file",
      new Blob(['{"type":"FeatureCollection","features":[]}'], {
        type: "application/geo+json",
      }),
      "synthetic_hierarchy.geojson"
    );
    const ingestDeny = await fetch(`${API_BASE}/geo/ingestion/upload`, {
      method: "POST",
      headers: { Authorization: `Bearer ${access_token}` },
      body: form,
    });
    expect(ingestDeny.status).toBe(403);
  });

  test("authorized planner ingests synthetic fixture, searches, navigates hierarchy, and inspects missing boundary", async ({
    page,
  }) => {
    await signInAs(page, "planner@e2e.gramlens.test");

    await page
      .getByRole("complementary")
      .getByRole("link", { name: "Geographic Intelligence" })
      .click();
    await expect(page).toHaveURL(/\/app\/explore$/);
    await expect(page.getByTestId("gramlens-map-container")).toBeVisible();

    // Open ingestion dialog and commit synthetic hierarchy fixture
    await page.getByRole("button", { name: /Import Geographic Dataset/i }).click();
    await expect(
      page.getByRole("dialog", { name: /Import Geographic Dataset/i })
    ).toBeVisible();

    await page.locator("#geo-upload-file").setInputFiles(FIXTURE_GEOJSON);
    await page.locator("#geo-mode").selectOption("commit");
    await page.getByRole("button", { name: "Validate & Import" }).click();

    await expect(page.getByText(/Batch Status:/i)).toBeVisible({ timeout: 10000 });
    await page.getByRole("button", { name: "Close", exact: true }).first().click();

    // Navigate hierarchy from State -> children -> inspect village
    await expect(page.getByText("Synthetic Test State")).toBeVisible({ timeout: 10000 });
    await page.getByText("Synthetic Test State").click();
    await expect(page.getByTestId("region-detail-panel")).toBeVisible();
    await expect(page.getByText("SYNTHETIC TEST FIXTURE", { exact: true })).toBeVisible();

    // Navigate hierarchy down from State -> District via Direct Child Units
    await page
      .getByTestId("region-detail-panel")
      .getByRole("button", { name: /Synthetic Test District Alpha/i })
      .click();
    await expect(page.getByTestId("region-detail-panel")).toContainText("0901");

    // Search by alias 'Purba Synthetic' and select result
    await page.locator("#geo-search-input").fill("Purba Synthetic");
    await expect(page.getByText("Synthetic Village East")).toBeVisible({ timeout: 10000 });
    await page.getByText("Synthetic Village East").click();

    await expect(page.getByTestId("region-detail-panel")).toContainText("09010101");
    await expect(page.getByTestId("region-detail-panel")).toContainText(
      "Synthetic Test Block North"
    );

    // Search unmapped hamlet without boundary geometry and verify missing-boundary alert
    await page.locator("#geo-search-input").fill("Unmapped Hamlet");
    await expect(page.getByText("Synthetic Unmapped Hamlet")).toBeVisible({ timeout: 10000 });
    await page.getByText("Synthetic Unmapped Hamlet").click();

    await expect(page.getByTestId("region-detail-panel")).toContainText(
      /Boundary Polygon Unavailable/i
    );
    await expect(page.getByTestId("region-detail-panel")).toContainText("LGD Unavailable");
  });
});
