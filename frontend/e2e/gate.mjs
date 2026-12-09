// gate.mjs — Functional, accessibility, motion, and responsive checks for the simplified 3-tab Fleet UI.
import { chromium } from "playwright-core";
import { BASE, CHROME_LAUNCH_OPTS, runChecks } from "./fixture.mjs";

const COORD_B = "55555555-5555-5555-5555-555555555555";
const EMPTY_ID = "99999999-9999-9999-9999-999999999999";

const isLocalUrl = (u) => {
  try {
    return new URL(u).hostname === "127.0.0.1";
  } catch {
    return u.startsWith("data:") || u.startsWith("blob:");
  }
};

function attachWatchers(page, errors, externalReqs, failedReqs) {
  page.on("console", (msg) => {
    if (msg.type() === "error") errors.push(`console.error: ${msg.text()}`);
  });
  page.on("pageerror", (err) => {
    errors.push(`pageerror: ${err?.message || err}`);
  });
  page.on("request", (req) => {
    const u = req.url();
    if (!isLocalUrl(u)) externalReqs.push(u);
  });
  page.on("requestfailed", (req) => {
    const u = req.url();
    const errText = req.failure()?.errorText || "";
    if (isLocalUrl(u) && !u.includes("/api/swarm/stream") && !errText.includes("ABORTED")) {
      failedReqs.push(`${u} (${errText})`);
    }
  });
}

const br = await chromium.launch(CHROME_LAUNCH_OPTS);

try {
  await runChecks("gate", async (check) => {
    const ctx = await br.newContext({ viewport: { width: 380, height: 844 } });
    const page = await ctx.newPage();
    const errors = [];
    const externalReqs = [];
    const failedReqs = [];
    attachWatchers(page, errors, externalReqs, failedReqs);

    await page.goto(BASE, { waitUntil: "networkidle" });
    await page.waitForSelector('[data-testid="progress-hero"]');
    await page.evaluate(() => {
      window.__FLEET_CALLS__ = { convs: [], files: [], sent: [] };
      window.sidecar = {
        ...(window.sidecar || {}),
        standalone: true,
        agent: {
          sendMessage: async (msg, id) => {
            window.__FLEET_CALLS__.sent.push({ msg, id });
            return { ok: true };
          },
        },
        ui: {
          toggleConversation: (id) => window.__FLEET_CALLS__.convs.push(id),
          toggleAuxPane: (req) => window.__FLEET_CALLS__.files.push(req),
        },
      };
    });

    await check("header renders pixel crown logo, title, status pill, single Settings button, and zero session dropdown", async () => {
      const crown = await page.locator('[data-testid="fleet-crown-logo"]').count();
      const title = ((await page.locator("header h1").textContent()) || "").trim();
      const status = ((await page.locator('[data-testid="header-status-badge"]').textContent()) || "").trim();
      const settingsBtn = await page.locator('header button[aria-label="Open settings"]').count();
      const selectCount = await page.locator('select[aria-label="Active swarm"]').count();
      const headerHeight = await page.locator("header").evaluate((el) => Math.round(el.getBoundingClientRect().height));
      return crown === 1 && Boolean(title) && Boolean(status) && settingsBtn === 1 && selectCount === 0 && headerHeight <= 60;
    });

    await check("exactly 3 tabs (Progress, Team, Harness) fit at 340px and 380px with 0px overflow", async () => {
      const tabLabels = await page.locator('nav[role="tablist"] button[role="tab"]').allTextContents();
      const ov380 = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      await page.setViewportSize({ width: 340, height: 844 });
      const ov340 = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      await page.setViewportSize({ width: 380, height: 844 });
      return (
        tabLabels.length === 3 &&
        tabLabels[0].startsWith("Progress") &&
        tabLabels[1].startsWith("Team") &&
        tabLabels[2].startsWith("Harness") &&
        ov380 <= 0 &&
        ov340 <= 0
      );
    });

    await check("fleet picker lists fleets and switches the pane to the chosen one", async () => {
      const picker = page.locator('select[aria-label="Select fleet"]');
      if ((await picker.count()) !== 1) return false;
      const options = (await picker.locator("option").allTextContents()).map((o) => o.trim());
      if (options.length < 2) return false;
      const before = ((await page.locator("header h1").textContent()) || "").trim();
      const beforeIndex = options.indexOf(before);
      const targetIndex = options.findIndex((o, i) => i !== beforeIndex && o !== before);
      if (targetIndex < 0) return false;
      await picker.selectOption({ index: targetIndex });
      await page.waitForFunction((t) => ((document.querySelector("header h1")?.textContent || "").trim()) === t, options[targetIndex]);
      if (beforeIndex >= 0) {
        await picker.selectOption({ index: beforeIndex });
        await page.waitForFunction((t) => ((document.querySelector("header h1")?.textContent || "").trim()) === t, before);
      }
      return true;
    });

    await check("Progress hero shows ProgressCircle, goal, and expanding step checklist", async () => {
      const ring = await page.locator('[data-testid="progress-hero"] [role="progressbar"]').count();
      const txt = (await page.locator('[data-testid="progress-hero"]').textContent()) || "";
      await page.locator('[data-testid="progress-tasks-toggle"]').click();
      await page.waitForSelector('[data-testid="progress-tasks-list"]');
      const listTxt = (await page.locator('[data-testid="progress-tasks-list"]').textContent()) || "";
      return ring === 1 && txt.includes("Verify Antigravity-native sidebar UX") && listTxt.includes("Sidecar Node store");
    });

    await check("Needs your call card submits inline reply cleanly and confirms via toast", async () => {
      await page.waitForSelector('[data-testid="needs-input-card"]');
      const cardTxt = (await page.locator('[data-testid="needs-input-card"]').textContent()) || "";
      const replyInput = page.locator('[data-testid="needs-input-card"] input').first();
      await replyInput.fill("Yes, go ahead and wrap up verification.");
      await page.locator('[data-testid="needs-input-card"] button[type="submit"]').first().click();
      await page.waitForSelector('[data-sonner-toast]');
      const toastTxt = (await page.locator('[data-sonner-toast]').first().textContent()) || "";
      return cardTxt.includes("Should I tag release/1.0.0 now?") && toastTxt.includes("Reply sent");
    });

    await check("Happening now shows live BorderTrail and plain-English activity", async () => {
      await page.waitForSelector('[data-testid="live-agents-card"]');
      const trailCount = await page.locator('[data-testid="live-agents-card"] [data-border-trail]').count();
      const cardTxt = (await page.locator('[data-testid="live-agents-card"]').textContent()) || "";
      return trailCount === 1 && cardTxt.includes("verifier") && !cardTxt.includes("read_file");
    });

    await check("Clicking a live agent opens Vaul drawer on 380px sidebar with Open chat action", async () => {
      await page.locator('[data-testid="agent-row-verifier"]').first().click();
      const dialog = page.locator('[role="dialog"]').last();
      await dialog.waitFor({ state: "visible" });
      const dlgTxt = (await dialog.textContent()) || "";
      await dialog.locator('button:has-text("Open chat")').click();
      const convCalls = await page.evaluate(() => window.__FLEET_CALLS__.convs);
      await dialog.locator('button[aria-label="Close"]').click();
      await page.waitForTimeout(200);
      return dlgTxt.includes("Sentinel") && convCalls.includes("33333333-3333-3333-3333-333333333333");
    });

    await check("Visual progress scrubber, Compare toggle, and native <dialog> lightbox work cleanly", async () => {
      await page.waitForSelector('[data-testid="progress-reel"]');
      await page.waitForFunction(() => {
        const img = document.querySelector('[data-testid="progress-reel"] img');
        return Boolean(img && img.complete && img.naturalWidth > 0);
      });
      await page.locator('[data-testid="progress-reel-scrubber"]').fill("0");
      await page.locator('[data-testid="progress-reel-scrubber"]').dispatchEvent("change");
      await page.locator('[data-testid="progress-compare-toggle"]').click();
      await page.waitForSelector('[data-testid="progress-compare-view"]');
      await page.locator('[data-testid="progress-compare-toggle"]').click();
      await page.locator('[data-testid="progress-reel-expand"]').click();
      const dlg = page.locator('dialog[data-testid="progress-lightbox"]');
      await page.waitForFunction(() => Boolean(document.querySelector('dialog[data-testid="progress-lightbox"]')?.hasAttribute("open")));
      await dlg.locator('button:has-text("Open file")').click();
      const fileCalls = await page.evaluate(() => window.__FLEET_CALLS__.files);
      await dlg.locator('button[aria-label="Close progress viewer"]').click();
      await page.waitForFunction(() => !document.querySelector('dialog[data-testid="progress-lightbox"]')?.hasAttribute("open"));
      return fileCalls.some((f) => f && f.tabType === "fileView" && String(f.uri || "").includes(".png"));
    });

    await check("Team tab renders active squad (hiding killed members), searches updates, and posts note", async () => {
      await page.locator("#tab-team").click();
      await page.waitForSelector('[data-testid="team-squad"]');
      const squadTxt = (await page.locator('[data-testid="team-squad"]').textContent()) || "";
      await page.locator('[data-testid="team-filter-signal"]').click();
      await page.locator('[data-testid="team-filter-all"]').click();
      const searchInput = page.locator('input[aria-label="Search updates"]');
      await searchInput.fill("backend");
      const filteredTxt = (await page.locator('[data-testid="team-updates"]').textContent()) || "";
      await searchInput.fill("nonexistent-xyz-token");
      await page.locator('button:has-text("Clear search")').click();
      await page.locator("#team-quick-note").fill("Please prioritize keeping it simple.");
      await page.locator('[data-testid="team-note-form"] button[type="submit"]').click();
      await page.waitForSelector('[data-sonner-toast]');
      await page.locator('[data-testid="team-graph-toggle"]').click();
      await page.waitForSelector('[data-testid="team-graph-body"]');
      const hasReplaySlider = (await page.locator('[data-testid="team-graph-replay"]').count()) === 1;
      await page.locator('[data-testid="team-graph-toggle"]').click();
      const ovTeam = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      return (
        squadTxt.includes("coordinator") &&
        squadTxt.includes("verifier") &&
        !squadTxt.includes("old-helper") &&
        filteredTxt.includes("Built sidecar backend") &&
        hasReplaySlider &&
        ovTeam <= 0
      );
    });

    await check("Harness tab renders Synced everywhere, Swarm upstream parity, Research baseline, Lessons learned, and runs Sync/Check", async () => {
      await page.locator("#tab-harness").click();
      await page.waitForSelector('[data-testid="harness-sync-card"]');
      await page.waitForSelector('[data-testid="harness-swarm-upstream-card"]');
      const hTxt = (await page.locator("#panel-harness").textContent()) || "";
      await page.locator("#panel-harness summary").click();
      await page.locator('[data-testid="harness-sync-all-btn"]').click();
      await page.waitForSelector('[data-sonner-toast]');
      await page.locator('[data-testid="harness-check-parity-btn"]').click();
      await page.locator('[data-testid="harness-check-updates-btn"]').click();
      const ovHarness = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      return (
        hTxt.includes("Synced everywhere") &&
        hTxt.includes("Swarm upstream parity") &&
        hTxt.includes("Research baseline") &&
        hTxt.includes("Lessons learned") &&
        hTxt.includes("Personal context") &&
        hTxt.includes("Memory promotion health") &&
        hTxt.includes("Suggested skills for this swarm") &&
        hTxt.includes("Workspace readiness") &&
        ovHarness <= 0
      );
    });

    await check("Theme switching lives strictly inside Settings and host theme-change message syncs Dark/Light", async () => {
      const outsideThemeBtn = await page.locator('header button:has-text("Dark"), header button[aria-label*="theme" i]').count();
      await page.locator('header button[aria-label="Open settings"]').click();
      await page.locator('[role="radiogroup"] button[role="radio"]:has-text("Dark")').click();
      const isDark = await page.evaluate(() => document.documentElement.getAttribute("data-theme") === "dark");
      await page.locator('[role="dialog"] button[aria-label="Close dialog"]').click();
      await page.waitForTimeout(200);
      await page.evaluate(() => {
        window.postMessage({ type: "theme-change", payload: { cssVariables: { "--background": "#ffffff" } } }, "*");
      });
      await page.waitForFunction(() => document.documentElement.getAttribute("data-theme") === "light");
      return outsideThemeBtn === 0 && isDark;
    });

    await check("Typography and self-hosted Geist font floors (>= 14px body, >= 12px UI) hold cleanly", async () => {
      const fontStats = await page.evaluate(async () => {
        await document.fonts.ready;
        const bodySize = parseFloat(getComputedStyle(document.body).fontSize);
        let minVisibleSize = 999;
        for (const el of document.querySelectorAll("body *")) {
          const st = getComputedStyle(el);
          if (st.display === "none" || st.visibility === "hidden" || el.classList.contains("sr-only")) continue;
          if (!el.childNodes.length || ![...el.childNodes].some((n) => n.nodeType === 3 && n.textContent?.trim())) continue;
          const sz = parseFloat(st.fontSize);
          if (sz > 0 && sz < minVisibleSize) minVisibleSize = sz;
        }
        return {
          bodySize,
          minVisibleSize,
          geistLoaded: document.fonts.check('14px "Geist"'),
          monoLoaded: document.fonts.check('12px "Geist Mono"'),
        };
      });
      return fontStats.bodySize >= 14 && fontStats.minVisibleSize >= 12 && fontStats.geistLoaded && fontStats.monoLoaded;
    });

    await check("Desktop 1440px renders MorphingDialog agent details cleanly with 0px overflow", async () => {
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.locator("#tab-progress").click();
      await page.waitForSelector('[data-testid="agent-row-verifier"]');
      await page.locator('[data-testid="agent-row-verifier"]').first().click();
      const dlg = page.locator('[role="dialog"]').last();
      await dlg.waitFor({ state: "visible" });
      await dlg.locator("button:has(svg)").first().click();
      const ov1440 = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      return ov1440 <= 0;
    });

    await ctx.close();

    // Isolated context to test intentional 404 frame fallback + recovery without polluting main console errors
    const fbCtx = await br.newContext({ viewport: { width: 380, height: 844 } });
    const fbPage = await fbCtx.newPage();
    let interceptFrame = true;
    await fbPage.route("**/api/frame*", async (route) => {
      if (interceptFrame) {
        await route.fulfill({ status: 404, body: "missing" });
      } else {
        await route.continue();
      }
    });
    await check("FrameImage handles 404 errors with fallback UI and recovers cleanly on Retry", async () => {
      await fbPage.goto(BASE, { waitUntil: "networkidle" });
      const fallback = fbPage.locator('[data-testid="progress-live-preview-img-fallback"]');
      await fallback.waitFor({ state: "visible", timeout: 5000 });
      const fallbackTxt = (await fallback.textContent()) || "";
      interceptFrame = false;
      await fallback.locator('button:has-text("Retry")').click();
      await fbPage.waitForFunction(() => {
        const img = document.querySelector('[data-testid="progress-live-preview-img"]');
        return Boolean(img && img.complete && img.naturalWidth > 0);
      });
      return fallbackTxt.includes("Preview unavailable");
    });
    await fbPage.unroute("**/api/frame*");
    await fbCtx.close();

    // Separate context testing strict sidebar session lock without standalone flag
    const sbCtx = await br.newContext({ viewport: { width: 380, height: 844 } });
    const sbPage = await sbCtx.newPage();
    attachWatchers(sbPage, errors, externalReqs, failedReqs);
    await sbPage.goto(`${BASE}/?conversationId=${COORD_B}`, { waitUntil: "networkidle" });
    await sbPage.waitForFunction(() => (document.querySelector("header h1")?.textContent || "").includes("Docs & Changelog"));

    await check("Sidebar session lock tracks window.sidecar.conversationId and shows empty state on unknown session", async () => {
      const t1 = (await sbPage.locator("header h1").textContent()) || "";
      await sbPage.evaluate((nextId) => {
        window.sidecar = { conversationId: nextId };
        window.dispatchEvent(new Event("focus"));
      }, EMPTY_ID);
      await sbPage.waitForSelector('[data-testid="empty-swarm-state"]');
      const emptyTxt = (await sbPage.locator('[data-testid="empty-swarm-state"]').textContent()) || "";
      return t1.includes("Docs & Changelog") && emptyTxt.includes("No active team in this chat");
    });

    await sbCtx.close();

    await check("zero console errors", () => errors.filter((e) => e.startsWith("console.error:")).length === 0);
    await check("zero uncaught page errors", () => errors.filter((e) => e.startsWith("pageerror:")).length === 0);
    await check("zero external network requests and failed local requests", () => externalReqs.length === 0 && failedReqs.length === 0);
  });
} finally {
  await br.close();
}
