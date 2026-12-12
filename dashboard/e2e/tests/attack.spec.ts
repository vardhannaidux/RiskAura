import { expect, test } from "@playwright/test";

const PASSWORD = process.env.RISKAURA_DEV_PASSWORD ?? "riskaura-dev";

test.skip(process.env.RISKAURA_E2E !== "1", "set RISKAURA_E2E=1 with the Compose stack running");

test("launching an attack in the Attack lab makes live decisions appear", async ({ context }) => {
  // 1. Sign in on the Attack lab (the JWT is shared by every service and kept in localStorage).
  const lab = await context.newPage();
  await lab.goto("/attacks");
  // one sign-in for the whole app, from the header account menu
  const header = lab.getByRole("banner");
  await header.getByRole("button", { name: "Sign in" }).click();
  await header.getByLabel("Username").fill("analyst");
  await header.getByLabel("Password").fill(PASSWORD);
  await header.getByRole("form", { name: "Sign in" }).getByRole("button", { name: "Sign in" }).click();
  await expect(header.getByLabel("Signed in user")).toContainText("analyst");
  const launchButton = lab.getByRole("button", { name: "Velocity burst" });
  await expect(launchButton).toBeVisible();
  await expect(lab.getByText(/Attack API not reachable/)).toHaveCount(0);

  // 2. Open the live feed in a second tab before launching, so no decision is missed.
  const feed = await context.newPage();
  await feed.goto("/transactions");
  await expect(feed.getByText(/Waiting for decisions|Txn/).first()).toBeVisible();

  // 3. Launch and check the attack API accepted it.
  await lab.getByLabel("Incidents per launch").fill("3");
  await launchButton.click();
  await expect(lab.getByRole("status").first()).toContainText(/Launched Velocity burst: \d+ incident\(s\), \d+ transactions/);
  // the Attack lab's own tracker shows this launch's transactions being scored
  await expect(lab.getByLabel("Attack outcome")).toContainText(/of [1-9]\d* scored flagged/);

  // 4. Decisions for the injected transactions stream into the live table over the WebSocket.
  const rows = feed.locator("tbody tr");
  await expect(rows.first()).toBeVisible();
  await expect(rows.first()).toContainText(/APPROVE|REVIEW|DECLINE/);
  expect(await rows.count()).toBeGreaterThan(0);
});
