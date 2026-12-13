import { expect, type Page, test } from "@playwright/test";

// Runs against a live stack: RISKAURA_E2E=1, the analyst password in RISKAURA_E2E_PASSWORD and
// (optionally) the viewer password in RISKAURA_E2E_VIEWER_PASSWORD. Nothing is hard-coded here.
const PASSWORD = process.env.RISKAURA_E2E_PASSWORD ?? process.env.RISKAURA_DEV_PASSWORD ?? "riskaura-dev";
const VIEWER_PASSWORD = process.env.RISKAURA_E2E_VIEWER_PASSWORD ?? PASSWORD;

test.skip(process.env.RISKAURA_E2E !== "1", "set RISKAURA_E2E=1 with the Compose stack running");

async function signIn(page: Page, user = "analyst", pw = PASSWORD, next = "/") {
  await page.goto(`/login?next=${encodeURIComponent(next)}`);
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password", { exact: true }).fill(pw);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("button", { name: new RegExp(`Account: ${user}`) })).toBeVisible();
}

test.describe("authentication", () => {
  test("a signed-out visitor is sent to login and back afterwards", async ({ page }) => {
    await page.goto("/cases");
    await expect(page).toHaveURL(/\/login\?next=%2Fcases/);
    await page.getByLabel("Username").fill("analyst");
    await page.getByLabel("Password", { exact: true }).fill("definitely-wrong");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert")).toBeVisible();
    await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("heading", { name: "Cases" })).toBeVisible();
  });

  test("signing out returns to the login page", async ({ page }) => {
    await signIn(page);
    await page.getByRole("button", { name: /Account: analyst/ }).click();
    await page.getByRole("menuitem", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login/);
  });
});

test("every module loads from the sidebar", async ({ page }) => {
  await signIn(page);
  const modules = ["Transactions", "System health", "Cases", "Investigate", "Graph intelligence", "Models & MLOps", "Attack simulator", "How it works", "Control room"];
  for (const m of modules) {
    await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: m }).click();
    await expect(page.getByRole("navigation", { name: "Breadcrumb" })).toContainText(m);
  }
});

test("viewers cannot launch attacks", async ({ page }) => {
  await signIn(page, "viewer", VIEWER_PASSWORD, "/attacks");
  await expect(page.getByText("Launching attacks needs the analyst role")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Launch / })).toHaveCount(0);
});

test("an attack launched in the simulator is detected live", async ({ page }) => {
  await signIn(page, "analyst", PASSWORD, "/attacks");
  await page.getByLabel("Incidents per launch").fill("2");
  await page.getByRole("button", { name: "Launch Velocity burst" }).click();
  const outcome = page.getByLabel("Attack outcome");
  await expect(outcome).toBeVisible();
  await expect(outcome).toContainText(/[1-9]\d* of [1-9]\d* scored flagged/, { timeout: 60_000 });
});

test("a transaction can be opened and explained from the explorer", async ({ page }) => {
  await signIn(page, "analyst", PASSWORD, "/transactions");
  const first = page.getByRole("button", { name: /^Open transaction / }).first();
  await expect(first).toBeVisible({ timeout: 30_000 });
  await first.click();
  await expect(page.getByRole("dialog")).toContainText("Why");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("the command palette jumps to a page", async ({ page }) => {
  await signIn(page);
  await page.keyboard.press("Control+k");
  await page.getByPlaceholder(/Search pages/).fill("graph");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Graph intelligence" })).toBeVisible();
});

test.describe("phone layout", () => {
  test.use({ viewport: { width: 390, height: 844 } });
  test("navigation lives in a drawer", async ({ page }) => {
    await signIn(page);
    await expect(page.getByRole("navigation", { name: "Main" })).toHaveCount(0);
    await page.getByRole("button", { name: "Open menu" }).click();
    await page.getByRole("link", { name: "Cases" }).click();
    await expect(page.getByRole("heading", { name: "Cases" })).toBeVisible();
  });
});
