// shots.mjs — Captures Progress, Team, and Harness screenshots at 1440x900 and 390x844 (Dark only).
import { chromium } from "playwright-core";
import fs from "node:fs";
import path from "node:path";
import { BASE, CHROME_LAUNCH_OPTS, OUT, ROOT } from "./fixture.mjs";

const SHOTS_DIR = path.join(OUT, "shots");
const DOCS_SHOTS = path.join(ROOT, "docs/screenshots");
fs.mkdirSync(SHOTS_DIR, { recursive: true });
fs.mkdirSync(DOCS_SHOTS, { recursive: true });

// Remove legacy 6-tab doc screenshots so docs/screenshots reflects current 3-tab UI cleanly
for (const oldFile of fs.readdirSync(DOCS_SHOTS)) {
  if (/^fleet-v2-(?:overview|ranks|graph|mobile-overview)-(?:light|dark)\.png$/.test(oldFile)) {
    fs.rmSync(path.join(DOCS_SHOTS, oldFile), { force: true });
  }
}

const br = await chromium.launch(CHROME_LAUNCH_OPTS);

try {
  for (const [vn, vp] of [["desktop", { width: 1440, height: 900 }], ["mobile", { width: 390, height: 844 }]]) {
    for (const scheme of ["dark"]) {
      const ctx = await br.newContext({ viewport: vp, colorScheme: scheme });
      const page = await ctx.newPage();
      await page.goto(BASE, { waitUntil: "networkidle" });
      await page.waitForSelector("#panel-progress");


      await page.waitForTimeout(180);
      await page.screenshot({ path: path.join(SHOTS_DIR, `ui-${vn}-${scheme}.png`) });
      await page.screenshot({
        path: path.join(DOCS_SHOTS, vn === "desktop" ? `fleet-v2-progress-${scheme}.png` : `fleet-v2-mobile-progress-${scheme}.png`),
      });

      if (vn === "desktop") {
        for (const tab of ["team", "harness"]) {
          await page.locator(`#tab-${tab}`).click();
          await page.waitForSelector(`#panel-${tab}`);
          await page.waitForTimeout(220);
          await page.screenshot({ path: path.join(SHOTS_DIR, `ui-${vn}-${tab}-${scheme}.png`) });
          await page.screenshot({ path: path.join(DOCS_SHOTS, `fleet-v2-${tab}-${scheme}.png`) });
        }
      }

      await ctx.close();
    }
  }
} finally {
  await br.close();
}
