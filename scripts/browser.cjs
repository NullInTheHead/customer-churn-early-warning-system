// Verify a running synthetic service only. Do not submit against a private workspace.
const assert = require("node:assert/strict");
const axe = require("axe-core");
const { chromium } = require("playwright");
const host = new URL(process.env.DEMO_BASE || "http://127.0.0.1:8000/");
const widths = [320, 390, 670, 770, 880, 990, 1180, 1440];

async function layout(page) {
  for (const width of widths) {
    await page.setViewportSize({ width, height: 860 });
    const overflows = await page.evaluate(() =>
      [...document.querySelectorAll("html, table, a, button, input, select")]
        .filter(
          (e) =>
            e.getClientRects().length &&
            e.getBoundingClientRect().right > innerWidth + 1,
        )
        .map((e) => e.tagName),
    );
    assert.deepEqual(overflows, [], page.url() + " overflows at " + width);
  }
  await page.evaluate(axe.source);
  const issues = await page.evaluate(async () => {
    const result = await window.axe.run({
      runOnly: {
        type: "tag",
        values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"],
      },
    });
    return result.violations.map((v) => [
      v.id,
      v.nodes.slice(0, 3).map((n) => [n.target, n.failureSummary]),
    ]);
  });
  assert.deepEqual(issues, []);
}

async function exercise(browser) {
  const context = await browser.newContext();
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const first = await page.goto(host.href, { timeout: 90000 });
  assert.equal(first.status(), 200);
  assert.match(
    first.headers()["content-security-policy"],
    /frame-ancestors 'none'/,
  );
  await page.getByText("Sample data", { exact: true }).waitFor();
  await layout(page);
  await page.getByRole("link", { name: "Open high risk" }).click();
  const id = await page.locator(".id").first().innerText();
  await page.locator(".id").first().press("Enter");
  const reviewUrl = page.url();
  await layout(page);
  const stale = await page.context().newPage();
  await stale.goto(reviewUrl);
  await page.selectOption("#id_state", "priority");
  await page.selectOption("#id_reason", "absence");
  await page.getByRole("button", { name: "Save decision" }).click();
  await page.getByRole("status").waitFor();
  assert(!(await page.locator("tbody").innerText()).includes(id));
  await stale.getByRole("button", { name: "Save decision" }).click();
  await stale.getByRole("heading", { name: "Review not saved" }).waitFor();
  const peer = await browser.newPage();
  await peer.goto(reviewUrl);
  assert.equal(await peer.locator(".change").count(), 0);
  const exported = await page.request.get(
    new URL("queue.csv?state=priority", host).href,
  );
  assert.equal(exported.status(), 200);
  assert((await exported.text()).includes(id));
  await page.getByRole("link", { name: "Model report" }).click();
  await layout(page);
  await page.getByRole("link", { name: "100%", exact: true }).click();
  assert.match(
    await page.locator(".capacity-readout").innerText(),
    /6942 visitors/,
  );
  await page.setViewportSize({ width: 360, height: 820 });
  await page.getByRole("link", { name: "Review queue" }).click();
  await page.fill("#id_q", id);
  await page.click(".filters button");
  await page.locator(".id").click();
  assert.match(await page.locator(".change").innerText(), /Long absence/);
  assert.deepEqual(errors, []);
  console.log(
    "Layout, accessibility, history, concurrent tabs, separate visitors, reports and CSV passed.",
  );
}
(async () => {
  const browser = await chromium.launch({
    channel: process.env.CHROME_CHANNEL || undefined,
  });
  try {
    await exercise(browser);
  } finally {
    await browser.close();
  }
})();
