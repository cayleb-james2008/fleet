// shots.mjs: Captures Overview, Ranks, Graph, and Harness screenshots at 1440x900 and 390x844 (light & dark) to .out/shots and docs/screenshots.
import { chromium } from "playwright-core";
import fs from "node:fs";
import path from "node:path";
import { BASE, CHROME_LAUNCH_OPTS, OUT, ROOT } from "./fixture.mjs";

const SHOTS_DIR = path.join(OUT, "shots");
const DOCS_SHOTS = path.join(ROOT, "docs/screenshots");
fs.mkdirSync(SHOTS_DIR, { recursive: true });
fs.mkdirSync(DOCS_SHOTS, { recursive: true });

const br = await chromium.launch(CHROME_LAUNCH_OPTS);

for (const [vn, vp] of [["desktop", { width: 1440, height: 900 }], ["mobile", { width: 390, height: 844 }]]) {
  for (const scheme of ["light", "dark"]) {
    const c = await br.newContext({ viewport: vp, colorScheme: scheme });
    const p = await c.newPage();
    await p.goto(BASE, { waitUntil: "networkidle" });
    await p.waitForSelector("#panel-overview");
    if (scheme === "dark") {
      await p.locator('button[aria-label="Open settings"]').click();
      await p.locator('div[role="dialog"] button[role="radio"]:has-text("Dark")').click();
      await p.locator('button[aria-label="Close dialog"]').click();
    }
    await p.waitForTimeout(150);
    await p.screenshot({ path: `${SHOTS_DIR}/ui-${vn}-${scheme}.png` });
    await p.screenshot({ path: `${SHOTS_DIR}/ui-${vn}-${scheme}-full.png`, fullPage: true });
    if (vn === "desktop") {
      await p.screenshot({ path: path.join(DOCS_SHOTS, `fleet-v2-overview-${scheme}.png`) });
    } else {
      await p.screenshot({ path: path.join(DOCS_SHOTS, `fleet-v2-mobile-overview-${scheme}.png`) });
    }

    if (vn === "desktop") {
      for (const tab of ["ranks", "graph", "harness"]) {
        await p.locator(`#tab-${tab}`).click();
        await p.waitForSelector(`#panel-${tab}`);
        await p.waitForTimeout(150);
        await p.screenshot({ path: `${SHOTS_DIR}/ui-${vn}-${tab}-${scheme}.png` });
        await p.screenshot({ path: path.join(DOCS_SHOTS, `fleet-v2-${tab}-${scheme}.png`) });
      }
    }
    await c.close();
  }
}

await br.close();
