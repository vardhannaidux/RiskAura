import { expect, test } from "@playwright/test";

const PASSWORD = process.env.RISKAURA_DEV_PASSWORD ?? "riskaura-dev";

test.skip(process.env.RISKAURA_E2E !== "1", "set RISKAURA_E2E=1 with the Compose stack running");

test("launching an attack in the Attack lab makes live decisions appear", async ({ context }) => {
  // 1. Sign in on the Attack lab (the JWT is shared by every service and kept in localStorage).
  const lab = await context.newPage();
  await lab.goto("/attacks");
  await lab.getByLabel("Username").fill("analyst");
  await lab.getByLabel("Password").fill(PASSWORD);
  await lab.getByRole("button", { name: "Sign in" }).click();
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
  await expect(lab.getByRole("status")).toContainText(/Launched Velocity burst: \d+ incident\(s\), \d+ transactions/);

  // 4. Decisions for the injected transactions stream into the live table over the WebSocket.
  const rows = feed.locator("tbody tr");
  await expect(rows.first()).toBeVisible();
  await expect(rows.first()).toContainText(/APPROVE|REVIEW|DECLINE/);
  expect(await rows.count()).toBeGreaterThan(0);
});
