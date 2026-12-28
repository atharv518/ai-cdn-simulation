import { chromium } from "playwright-core";
import { strict as assert } from "node:assert";
import { setTimeout as delay } from "node:timers/promises";
import { env } from "node:process";
const root = env.DASHBOARD_URL;
const trusted = [root, env.TEST_GATEWAY];
assert(
  trusted.every((u) =>
    ["localhost", "127.0.0.1"].includes(new URL(u).hostname),
  ),
);
const browser = await chromium.launch({
  channel: env.TEST_BROWSER || "chrome",
  headless: true,
  args: ["--disable-background-networking", "--no-proxy-server"],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 970 } });
const errors = [];
page.on("pageerror", (e) => {
  console.error(e.message);
  errors.push(e.message);
});
page.on("console", (msg) => {
  if (msg.type() === "error") console.log(msg.text().slice(0, 200));
});
await page.route("**/*", (r) => {
  const u = new URL(r.request().url());
  if (trusted.includes(u.origin)) return r.continue();
  errors.push(u.origin);
  return r.abort();
});
const text = (t) => page.getByText(t, { exact: true }).first().waitFor();
const button = (t) =>
  page.getByRole("button", { name: t, exact: true }).first().click();
const nav = async (name) => {
  await page.locator("nav").getByText(name, { exact: true }).click();
  await page.locator("main section").first().waitFor();
  console.log(name);
};
const snap = (name) =>
  page.screenshot({ path: "test-results/" + name + ".png", fullPage: true });
page.setDefaultTimeout(12000);
try {
  for (let i = 0; i < 40; i++) {
    try {
      await page.goto(root);
      break;
    } catch {
      await delay(400);
    }
  }
  await page.locator(".leaflet-marker-icon").first().waitFor();
  await page.locator(".recharts-surface").first().waitFor();
  await text("24");
  await snap("overview");
  await button("15s");
  await text("Paused");
  await button("Refresh");
  await button("Resume");
  await button("Admin access");
  await page.getByLabel("Admin token").fill(env.ADMIN_API_TOKEN);
  await button("Connect");
  await text("Admin");
  await nav("Topology");
  await button("Gateway");
  await button("World");
  await nav("Live monitoring");
  await button("Send request");
  await text("Full request trace");
  await nav("Intelligent routing");
  await button("Test decision");
  await text("Weighted penalty");
  await nav("AI analytics");
  await text("Feature importance");
  await nav("Cache management");
  await button("Warm object");
  await text("Object warmed in Mumbai");
  await button("Make cold");
  await text("1 object removed from Mumbai");
  await nav("Failover");
  await button("Inject failure");
  await text("Recover edge");
  await button("Recover edge");
  await page.getByLabel("Primary region").selectOption("asia-southeast1");
  await button("Use primary");
  await text("Manual preference saved");
  await page.getByText(/Current Orchestrator · asia-southeast1/).waitFor();
  await button("Automatic");
  await text("Automatic routing restored");
  await nav("Simulation lab");
  await page.getByLabel("Scenario").selectOption("low_bandwidth");
  await page.getByLabel("Profile name").fill("Test profile");
  await button("Save profile");
  await text("Profile saved");
  await page.getByLabel("Load saved settings").selectOption("Test profile");
  await page.getByLabel("Algorithm").selectOption("ai_assisted");
  await button("Run simulation");
  await text("Packet loss drop");
  await button("Apply to live config");
  await page.getByText(/Active config updated/).waitFor();
  await nav("Live monitoring");
  await button("Send request");
  await text("Full request trace");
  await nav("AI analytics");
  await page.locator(".recharts-surface").first().waitFor();
  await nav("Simulation lab");
  await button("Reset");
  await text("Configuration and overrides reset");
  await nav("Performance");
  await button("Run benchmarks");
  await text("Six comparisons saved in experiment history");
  await page.locator(".recharts-bar").first().waitFor();
  await page.getByLabel("Measure").selectOption("failure_rate");
  await nav("History");
  await page.getByRole("checkbox").first().check();
  await page.getByRole("checkbox").nth(1).check();
  await text("P95 latency");
  await page.setViewportSize({ width: 390, height: 844 });
  for (const route of [
    "",
    "topology",
    "monitor",
    "routing",
    "analytics",
    "cache",
    "failover",
    "lab",
    "performance",
    "history",
  ]) {
    await page.goto(root + "/" + route);
    await page.locator("main section").first().waitFor();
    await delay(350);
    if (!route) await snap("mobile");
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
      route + " overflows",
    );
  }
  await button("Admin");
  await button("End admin session");
  await text("Admin access");
  assert.deepEqual(errors, []);
  console.log("10 desktop and mobile routes passed");
} catch (e) {
  await snap("failure");
  throw e;
} finally {
  await browser.close();
}
