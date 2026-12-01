// replay.mjs — Keyboard navigation, rapid tab switching, and reduced-motion verification.
import { chromium } from "playwright-core";
import { BASE, CHROME_LAUNCH_OPTS, runChecks } from "./fixture.mjs";

const br = await chromium.launch(CHROME_LAUNCH_OPTS);

try {
  await runChecks("replay", async (check) => {
    const ctx = await br.newContext({ viewport: { width: 380, height: 844 } });
    const page = await ctx.newPage();
    const pageErrors = [];
    page.on("pageerror", (e) => pageErrors.push(e?.message || String(e)));

    await page.goto(BASE, { waitUntil: "networkidle" });
    await page.waitForSelector("#tab-progress");

    await check("ArrowRight moves tab focus to Team", async () => {
      await page.locator("#tab-progress").focus();
      await page.keyboard.press("ArrowRight");
      await page.waitForSelector("#panel-team");
      return (await page.locator("#tab-team").getAttribute("aria-selected")) === "true";
    });

    await check("End moves tab focus to Harness and Home returns to Progress", async () => {
      await page.keyboard.press("End");
      await page.waitForSelector("#panel-harness");
      const atHarness = (await page.locator("#tab-harness").getAttribute("aria-selected")) === "true";
      await page.keyboard.press("Home");
      await page.waitForSelector("#panel-progress");
      const atProgress = (await page.locator("#tab-progress").getAttribute("aria-selected")) === "true";
      return atHarness && atProgress;
    });

    await check("rapid tab switching keeps zero horizontal overflow", async () => {
      for (let i = 0; i < 6; i++) {
        await page.locator(i % 3 === 0 ? "#tab-team" : i % 3 === 1 ? "#tab-harness" : "#tab-progress").click();
      }
      const ov = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      return ov <= 0;
    });

    await ctx.close();

    const rmCtx = await br.newContext({ viewport: { width: 380, height: 844 }, reducedMotion: "reduce" });
    const rmPage = await rmCtx.newPage();
    rmPage.on("pageerror", (e) => pageErrors.push(e?.message || String(e)));
    await rmPage.goto(BASE, { waitUntil: "networkidle" });
    await rmPage.waitForSelector('[data-testid="live-agents-card"]');

    await check("reduced motion renders static BorderTrail and keeps UI responsive", async () => {
      const trailState = await rmPage.locator('[data-testid="live-agents-card"] [data-border-trail]').getAttribute("data-border-trail");
      return trailState === "still";
    });
    await rmCtx.close();

    await check("zero uncaught page errors during replay", () => pageErrors.length === 0);
  });
} finally {
  await br.close();
}
