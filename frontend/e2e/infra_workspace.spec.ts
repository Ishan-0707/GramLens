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

test.describe("GramLens Phase 4 Infrastructure & Public-Service E2E", () => {
  test("redirects unauthenticated /app/infrastructure to /login and enforces API auth", async ({
    page,
    request,
  }) => {
    await page.goto("/app/infrastructure");
    await expect(page).toHaveURL(/\/login$/);

    const facResp = await request.get(`${API_BASE}/infrastructure/facilities`);
    expect(facResp.status()).toBe(401);
  });

  test("viewer can inspect infrastructure workspace read-only but cannot upload, create, or verify", async ({
    page,
    request,
  }) => {
    await signInAs(page, "viewer@e2e.gramlens.test");

    await page
      .getByRole("complementary")
      .getByRole("link", { name: "Infrastructure" })
      .click();
    await expect(page).toHaveURL(/\/app\/infrastructure$/);
    await expect(page.getByText("Infrastructure & Public-Service Registry")).toBeVisible();

    // Viewer must NOT see Add Facility button or Data Import tab
    await expect(page.getByRole("button", { name: /Add Facility/i })).toHaveCount(0);
    await expect(page.getByRole("tab", { name: "Data Import" })).toHaveCount(0);

    // Backend API also enforces 403 on viewer mutations
    const tokenResp = await request.post("http://127.0.0.1:5179/auth/v1/token", {
      data: { email: "viewer@e2e.gramlens.test" },
    });
    const { access_token } = (await tokenResp.json()) as { access_token: string };

    const createDeny = await fetch(`${API_BASE}/infrastructure/taxonomy/categories`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${access_token}`,
        "content-type": "application/json",
      },
      body: JSON.stringify({ code: "forbidden_cat", name: "X", description: "Y" }),
    });
    expect(createDeny.status).toBe(403);
  });

  test("planner uploads CSV dataset, previews rejections, commits, updates state, verifies, and inspects history", async ({
    page,
    request,
  }) => {
    // Ensure synthetic geographic hierarchy fixture is present in this org
    const tokenResp = await request.post("http://127.0.0.1:5179/auth/v1/token", {
      data: { email: "planner@e2e.gramlens.test" },
    });
    const { access_token } = (await tokenResp.json()) as { access_token: string };

    const entCheck = await fetch(`${API_BASE}/geo/entities?q=Synthetic Village East`, {
      headers: { Authorization: `Bearer ${access_token}` },
    });
    const entData = (await entCheck.json()) as { items: Array<{ id: string }> };

    await signInAs(page, "planner@e2e.gramlens.test");

    if (entData.items.length === 0) {
      await page.goto("/app/explore");
      await page.getByRole("button", { name: /Import Geographic Dataset/i }).click();
      await page.locator("#geo-upload-file").setInputFiles(FIXTURE_GEOJSON);
      await page.locator("#geo-mode").selectOption("commit");
      await page.getByRole("button", { name: "Validate & Import" }).click();
      await expect(page.getByText(/Batch Status:/i)).toBeVisible({ timeout: 10000 });
      await page.getByRole("button", { name: "Close", exact: true }).first().click();
    }

    // Open Infrastructure Workspace -> Data Import tab
    await page
      .getByRole("complementary")
      .getByRole("link", { name: "Infrastructure" })
      .click();
    await expect(page).toHaveURL(/\/app\/infrastructure$/);

    await page.getByRole("tab", { name: "Data Import" }).click();
    await page.locator("#infra-import-file").setInputFiles(FIXTURE_FACILITIES_CSV);
    await page.getByLabel(/Mark imported records as Synthetic/i).check();
    await page.getByRole("button", { name: /Upload & Preview Validation/i }).click();

    // Verify preview shows 2 valid + 1 rejected row
    await expect(page.getByTestId("infra-ingestion-preview")).toBeVisible({ timeout: 10000 });
    await expect(page.getByTestId("infra-ingestion-preview")).toContainText("Valid: 2 / 3");
    await expect(page.getByTestId("infra-ingestion-preview")).toContainText("Rejected: 1");

    // Explicit commit transitions cleanly to Facility Directory
    await page.getByRole("button", { name: /Commit Validated Import/i }).click();
    await expect(page.getByRole("tab", { name: "Facility Directory" })).toHaveAttribute(
      "aria-selected",
      "true",
      { timeout: 10000 }
    );
    await expect(page.getByRole("heading", { name: /Facilities \(2\)/ })).toBeVisible({
      timeout: 10000,
    });

    // Open detail drawer for imported school, update physical condition & verify
    await page.getByRole("button", { name: "Synthetic E2E Primary School East" }).click();
    await expect(page.getByLabel("Physical condition update")).toBeVisible({ timeout: 8000 });

    await page.getByLabel("Physical condition update").selectOption("good");
    await page.getByRole("button", { name: "Save Physical Condition" }).click();

    await page.getByLabel("Verification status", { exact: true }).selectOption("verified");
    await page.getByPlaceholder("Verification review notes...").fill("Verified during E2E audit.");
    await page.getByRole("button", { name: /Apply Decision/i }).click();

    await expect(page.getByText("verified", { exact: true }).first()).toBeVisible({
      timeout: 8000,
    });
    await expect(
      page.getByRole("heading", { name: /Facility Change History \(3\)/ })
    ).toBeVisible();
    await expect(page.getByText(/physical condition/i).first()).toBeVisible();
    await expect(page.getByText("Verified during E2E audit.")).toBeVisible();

    // Check MapLibre Explorer displays Facilities layer toggle cleanly
    await page.goto("/app/explore");
    await expect(page.getByLabel("Facilities")).toBeVisible({ timeout: 8000 });
  });
});
