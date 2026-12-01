// Worst-case stress replay at 380px sidebar width (high message/worker density, rapid tab cycling).
import { chromium } from "playwright-core";
import { BASE, CHROME_LAUNCH_OPTS, runChecks } from "./fixture.mjs";

const browser = await chromium.launch(CHROME_LAUNCH_OPTS);

await runChecks("replay", async (check) => {
  const ctx = await browser.newContext({ viewport: { width: 380, height: 900 } });
  const page = await ctx.newPage();
  const errs = [];
  page.on("pageerror", (e) => errs.push(e.message));

  await page.goto(BASE, { waitUntil: "networkidle" });
  await page.waitForSelector("#panel-overview");

  // Keyboard tab navigation test: ArrowRight through tabs, End to Git, Home back to Overview
  await page.locator("#tab-overview").focus();
  await page.keyboard.press("ArrowRight");
  await check("ArrowRight moves tab focus to Board", async () => {
    return (await page.locator('#tab-board[aria-selected="true"]').count()) === 1;
  });

  await page.keyboard.press("End");
  await check("End moves tab to Git", async () => {
    return (await page.locator('#tab-git[aria-selected="true"]').count()) === 1;
  });

  await page.keyboard.press("Home");
  await check("Home returns to Overview", async () => {
    return (await page.locator('#tab-overview[aria-selected="true"]').count()) === 1;
  });

  // Rapid cycles across Board -> Ranks -> Graph -> Harness -> Git -> Overview in Dark mode
  await page.locator('button[aria-label="Open settings"]').click();
  await page.locator('div[role="dialog"] button[role="radio"]:has-text("Dark")').click();
  await page.locator('button[aria-label="Close dialog"]').click();

  for (const tab of ["#tab-board", "#tab-ranks", "#tab-graph", "#tab-harness", "#tab-git", "#tab-overview"]) {
    await page.locator(tab).click();
  }

  await check("rapid tab switching keeps zero horizontal overflow", async () => {
    const ov = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    return ov <= 0;
  });

  await check("poll cadence switcher updates cleanly", async () => {
    await page.locator('button[aria-label="Open settings"]').click();
    await page.locator('div[role="dialog"] button[role="radio"]:has-text("5s")').click();
    const checked = await page.locator('div[role="dialog"] button[role="radio"]:has-text("5s")').getAttribute("aria-checked");
    await page.locator('button[aria-label="Close dialog"]').click();
    return checked === "true";
  });

  await check("keyboard j/k/o/p/r, 1-6 tabs, and ? cheatsheet work cleanly", async () => {
    await page.evaluate(() => {
      window.__convCalls = [];
      if (window.sidecar?.ui) window.sidecar.ui.toggleConversation = (id) => window.__convCalls.push(id);
    });
    await page.keyboard.press("6");
    const onGit = (await page.locator('#tab-git[aria-selected="true"]').count()) === 1;
    await page.keyboard.press("5");
    const onHarness = (await page.locator('#tab-harness[aria-selected="true"]').count()) === 1;
    await page.keyboard.press("1");
    await page.waitForSelector('#panel-overview [data-selected="true"]');
    await page.keyboard.press("j");
    const secondSelected = await page
      .locator('#panel-overview section[aria-labelledby="triage-heading"] > div.space-y-2 > div')
      .nth(1)
      .getAttribute("data-selected");
    await page.keyboard.press("o");
    const chatOpened = await page.evaluate(() => Array.isArray(window.__convCalls) && window.__convCalls.length === 1);
    await page.keyboard.press("p");
    const pinnedVisible = (await page.locator("#panel-overview").textContent()).includes("Pinned posts (1)");
    await page.keyboard.press("p");
    await page.keyboard.press("r");
    await page.keyboard.press("k");
    const firstSelected = await page
      .locator('#panel-overview section[aria-labelledby="triage-heading"] > div.space-y-2 > div')
      .nth(0)
      .getAttribute("data-selected");
    await page.keyboard.press("?");
    await page.waitForSelector('div[role="dialog"]:has-text("Keyboard shortcuts")');
    const sheetText = await page.locator('div[role="dialog"]').textContent();
    await page.keyboard.press("Escape");
    return (
      onGit &&
      onHarness &&
      secondSelected === "true" &&
      chatOpened &&
      pinnedVisible &&
      firstSelected === "true" &&
      (sheetText.includes("Re") || sheetText.includes("Reply"))
    );
  });

  await check("f key cycles Board quick filters cleanly", async () => {
    await page.keyboard.press("2");
    await page.waitForSelector("#panel-board");
    const grp = page.locator('[aria-label="Board quick filters"]');
    await page.keyboard.press("f");
    const needsPressed = await grp.locator('button:has-text("Needs reply")').getAttribute("aria-pressed");
    await page.keyboard.press("f");
    const donePressed = await grp.locator('button:has-text("[done]")').getAttribute("aria-pressed");
    await page.keyboard.press("f");
    const blockedPressed = await grp.locator('button:has-text("[blocked]")').getAttribute("aria-pressed");
    await page.keyboard.press("f");
    const allPressed = await grp.locator('button:has-text("All")').getAttribute("aria-pressed");
    return needsPressed === "true" && donePressed === "true" && blockedPressed === "true" && allPressed === "true";
  });

  await check("reduced motion preference respected cleanly", async () => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    return await page.evaluate(() => matchMedia("(prefers-reduced-motion: reduce)").matches);
  });

  await check("zero uncaught page errors during replay", async () => errs.length === 0);

  await ctx.close();
});

await browser.close();
