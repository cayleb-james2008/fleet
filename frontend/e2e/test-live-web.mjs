// test-live-web.mjs — Verifies offline dist-live-web/index.html bundle across Progress, Team, and Harness tabs.
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";
import { CHROME_LAUNCH_OPTS } from "./fixture.mjs";

const root = path.resolve(import.meta.dirname, "../..");
const htmlPath = path.join(root, "dist-live-web/index.html");
if (!fs.existsSync(htmlPath)) {
  console.error(`Missing ${htmlPath} — run npm run build:live-web first`);
  process.exit(1);
}

const errors = [];
const external = [];

function checkPred(label, ok) {
  if (!ok) {
    errors.push(`FAIL: ${label}`);
    console.error(`  FAIL ${label}`);
  } else {
    console.log(`  ok  ${label}`);
  }
}

const br = await chromium.launch(CHROME_LAUNCH_OPTS);
try {
  const ctx = await br.newContext({ viewport: { width: 380, height: 844 } });
  const page = await ctx.newPage();
  const consoleErrors = [];
  const pageErrors = [];

  page.on("console", (m) => m.type() === "error" && consoleErrors.push(m.text()));
  page.on("pageerror", (e) => pageErrors.push(e?.message || String(e)));
  page.on("request", (req) => {
    const u = req.url();
    if (!u.startsWith("file://") && !u.startsWith("data:") && !u.startsWith("blob:")) external.push(u);
  });

  await page.goto(`file://${htmlPath}`, { waitUntil: "networkidle" });
  await page.waitForSelector('[data-testid="progress-hero"]');

  const fontsOk = await page.evaluate(async () => {
    await document.fonts.ready;
    return document.fonts.check('14px "Geist"') && document.fonts.check('12px "Geist Mono"');
  });
  checkPred("offline Geist fonts embedded & loaded with zero network font requests", fontsOk);

  const heroTxt = (await page.locator('[data-testid="progress-hero"]').textContent()) || "";
  checkPred("Progress hero and live goal load cleanly in 380px sidebar", heroTxt.includes("Swarm Command Center"));

  await page.locator('[data-testid="progress-tasks-toggle"]').click();
  await page.waitForSelector('[data-testid="progress-tasks-list"]');
  checkPred("Progress step disclosure expands workstreams cleanly", (await page.locator('[data-testid="progress-tasks-list"]').count()) === 1);

  await page.locator('[data-testid="needs-input-card"] input').first().fill("Yes, enable strict Vary header.");
  await page.locator('[data-testid="needs-input-card"] button[type="submit"]').first().click();
  await page.waitForSelector('[data-sonner-toast]');
  checkPred("Inline reply submits cleanly and shows Sonner confirmation", (await page.locator('[data-sonner-toast]').count()) >= 1);

  await page.locator("#tab-team").click();
  await page.waitForSelector('[data-testid="team-squad"]');
  await page.locator('[data-testid="team-copy-handoff-btn"]').click();
  await page.locator('input[aria-label="Search updates"]').fill("backend");
  await page.locator("#team-quick-note").fill("Keep progress clean and simple.");
  await page.locator('[data-testid="team-note-form"] button[type="submit"]').click();
  const teamOv = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  checkPred("Team tab squad, search updates, and note composer work with 0px overflow", teamOv <= 0);

  await page.locator("#tab-harness").click();
  await page.waitForSelector('[data-testid="harness-sync-card"]');
  await page.locator('[data-testid="harness-sync-all-btn"]').click();
  await page.locator('[data-testid="harness-refresh-context-btn"]').click();
  await page.locator('[data-testid="harness-context-preview-toggle"]').click();
  await page.waitForSelector('[data-testid="harness-context-preview-body"]');
  await page.locator('[data-testid="harness-recommended-skills-card"] button:has-text("Share to team")').first().click();
  await page.waitForTimeout(150);
  const harnessText = (await page.locator("#panel-harness").textContent()) || "";
  checkPred(
    "Harness tab Synced everywhere, Baseline, Lessons, Personal Context, Promotion Health, and Suggested Skills work offline",
    (await page.locator('[data-testid="harness-lessons-card"]').count()) === 1 &&
      harnessText.includes("7/7 layers") &&
      harnessText.includes("Memory promotion health") &&
      harnessText.includes("Suggested skills for this swarm") &&
      harnessText.includes("Workspace readiness"),
  );

  await page.locator('header button[aria-label="Open settings"]').click();
  await page.locator('[role="radiogroup"] button[role="radio"]:has-text("Dark")').click();
  await page.locator('button[aria-label="Close dialog"]').click();
  await page.waitForFunction(() => document.documentElement.getAttribute("data-theme") === "dark");
  await page.setViewportSize({ width: 1440, height: 900 });
  const deskOv = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  checkPred("Dark mode + 1440px desktop viewport render with 0px overflow", deskOv <= 0);

  checkPred("zero external calls, console errors, or page errors", external.length === 0 && consoleErrors.length === 0 && pageErrors.length === 0);
  await ctx.close();
} finally {
  await br.close();
}

if (errors.length > 0) {
  console.error(`\nlive-web: FAILED (${errors.length})`);
  process.exit(1);
}
console.log("\nlive-web: 8/8 checks passed");
