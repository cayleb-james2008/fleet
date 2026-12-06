#!/usr/bin/env node
/**
 * ui-registry — Free, license-gated UI component & block registry CLI.
 *
 * Searches and vendors real MIT-licensed components (Arc UI public registry +
 * curated Bencho MIT free blocks + house library references) with host token
 * bridge CSS generation and provenance tracking. Refuses paid/non-commercial
 * tiers (HorizonX, Grainient, uberdesigner, Jiro, Arc Pro, Bencho Pro).
 */
import fs from "node:fs";
import path from "node:path";
import os from "node:os";

const UIARC_INDEX_URL = "https://uiarc.dev/r/registry.json";
const UIARC_ITEM_URL = (name) => `https://uiarc.dev/r/${encodeURIComponent(name)}.json`;
const ILLOS_CATALOG_URL = "https://illos.dev/catalog.json";
const ILLOS_ITEM_URL = (theme, id) => `https://illos.dev/r/${encodeURIComponent(theme)}/${encodeURIComponent(id)}.json`;
const CACHE_DIR = path.join(os.homedir(), ".cache", "ui-registry");
const CACHE_FILE = path.join(CACHE_DIR, "uiarc-registry.json");
const ILLOS_CACHE_FILE = path.join(CACHE_DIR, "illos-catalog.json");
const CACHE_TTL_MS = 24 * 60 * 60 * 1000;
const ILLOS_THEMES = new Set(["shader", "hud", "isometric", "interface", "cybernetics"]);
const FREE_ILLOS_THEMES = new Set(["shader", "hud", "isometric", "interface"]);

const BLOCKED_PAID_OR_RESTRICTED = new Map([
  ["horizonx", "Paid subscription ($39.99/mo); MCP requires active paid membership."],
  ["grainient", "Paid asset store ($149/yr or $299 lifetime); no code component library."],
  ["uberdesigner", "Free tier is strictly non-commercial ('personal use only'); commercial use requires paid plan."],
  ["jiro", "Paid/freemium prompt store with login-gated MCP."],
  ["arc-pro", "Paid Pro tier ($249); use free MIT items from @uiarc instead."],
  ["bencho-pro", "Paid Pro tier (EUR 99/yr); use MIT free blocks from @bencho-mit instead."],
  ["illos-pro", "Paid Pro tier ($69); use the 83 free commercial-safe @illos spot illustrations (shader, hud, isometric, interface) or clean-room House telemetry primitives."],
  ["illos-cybernetics", "All 20 Cybernetics illustrations on Illos.dev are paid Pro ($69, 0 free); never copy previews. Use free @illos themes (hud, shader, isometric, interface) or clean-room real-data telemetry cards."],
  ["cybernetics", "Illos Cybernetics theme is paid Pro ($69, 0 free); use free @illos themes (hud, shader, isometric, interface) or clean-room real-data telemetry cards."],
]);

const BENCHO_MIT_FREE = [
  { name: "dock", title: "Magnifying dock", description: "macOS magnifying dock with proximity scaling.", url: "https://bencho.dev/blocks/dock", license: "MIT" },
  { name: "action-node", title: "Action node", description: "Interactive workflow node block.", url: "https://bencho.dev/blocks/action-node", license: "MIT" },
  { name: "ascii-wake", title: "ASCII wake", description: "Interactive ASCII wake micro-block.", url: "https://bencho.dev/blocks/ascii-wake", license: "MIT" },
  { name: "aspect", title: "Aspect", description: "Interactive aspect ratio control.", url: "https://bencho.dev/blocks/aspect", license: "MIT" },
  { name: "asset-swap", title: "Asset swap", description: "Interactive asset swap transition.", url: "https://bencho.dev/blocks/asset-swap", license: "MIT" },
  { name: "card-swap", title: "Card swap", description: "Interactive card stack swap.", url: "https://bencho.dev/blocks/card-swap", license: "MIT" },
  { name: "carousel", title: "Carousel", description: "Tactile interactive carousel.", url: "https://bencho.dev/blocks/carousel", license: "MIT" },
  { name: "checklist", title: "Checklist", description: "Interactive animated checklist.", url: "https://bencho.dev/blocks/checklist", license: "MIT" },
];

async function fetchJson(url) {
  const res = await fetch(url, { headers: { Accept: "application/json", "User-Agent": "ui-registry/1.0" } });
  if (!res.ok) throw new Error(`HTTP ${res.status} fetching ${url}`);
  return res.json();
}

async function loadArcRegistry(forceRefresh = false) {
  try {
    if (!forceRefresh && fs.existsSync(CACHE_FILE)) {
      const st = fs.statSync(CACHE_FILE);
      if (Date.now() - st.mtimeMs < CACHE_TTL_MS) {
        return JSON.parse(fs.readFileSync(CACHE_FILE, "utf8"));
      }
    }
  } catch {
    // ignore stale cache read errors
  }
  const data = await fetchJson(UIARC_INDEX_URL);
  fs.mkdirSync(CACHE_DIR, { recursive: true });
  fs.writeFileSync(CACHE_FILE, JSON.stringify(data), "utf8");
  return data;
}

function normalizeIllosFreeCatalog(data) {
  const list = Array.isArray(data) ? data : data?.illustrations || [];
  return list
    .filter((entry) => entry && entry.access === "free" && typeof entry.page === "string")
    .map((entry) => {
      const parts = entry.page.replace(/\/+$/, "").split("/");
      const slug = parts[parts.length - 1] || "";
      const themeSlug = parts[parts.length - 2] || String(entry.theme || "").toLowerCase();
      return {
        id: `${themeSlug}/${slug}`,
        themeSlug,
        slug,
        theme: entry.theme || themeSlug,
        name: entry.name || slug,
        sentence: entry.sentence || "",
        size: entry.size || "spot",
        access: "free",
        page: entry.page,
        svg: entry.svg || "",
      };
    })
    .filter((it) => it.themeSlug && it.slug && FREE_ILLOS_THEMES.has(it.themeSlug));
}

async function loadIllosCatalog(forceRefresh = false) {
  try {
    if (!forceRefresh && fs.existsSync(ILLOS_CACHE_FILE)) {
      const st = fs.statSync(ILLOS_CACHE_FILE);
      if (Date.now() - st.mtimeMs < CACHE_TTL_MS) {
        return normalizeIllosFreeCatalog(JSON.parse(fs.readFileSync(ILLOS_CACHE_FILE, "utf8")));
      }
    }
  } catch {
    // ignore stale cache read errors
  }
  const data = await fetchJson(ILLOS_CATALOG_URL);
  fs.mkdirSync(CACHE_DIR, { recursive: true });
  fs.writeFileSync(ILLOS_CACHE_FILE, JSON.stringify(data), "utf8");
  return normalizeIllosFreeCatalog(data);
}

function parseIllosId(rawId) {
  const stripped = String(rawId || "").trim();
  const explicit = stripped.startsWith("@illos/");
  const body = explicit ? stripped.slice("@illos/".length) : stripped;
  const match = body.match(/^([a-z-]+)\/([a-z0-9-]+)$/i);
  if (!match) return null;
  const theme = match[1].toLowerCase();
  const slug = match[2].toLowerCase();
  if (!explicit && !ILLOS_THEMES.has(theme)) return null;
  return { theme, slug, fullId: `${theme}/${slug}` };
}

function checkBlockedQuery(q) {
  const low = q.toLowerCase();
  for (const [k, reason] of BLOCKED_PAID_OR_RESTRICTED) {
    if (low.includes(k)) {
      return { blocked: true, source: k, reason };
    }
  }
  return { blocked: false };
}

function buildBridgeCss(preset) {
  // Maps Arc UI semantic tokens non-destructively onto house-frontend / open-ro / ergon tokens
  // without clobbering existing --surface or --background definitions in the host theme.
  const accent = preset === "ergon" ? "var(--ink-button, var(--blue, #111318))" : "var(--ink, #111318)";
  const accentFg = preset === "ergon" ? "var(--ink-button-fg, #fdfdfe)" : "var(--surface, #fcfcfc)";
  return `/* Generated by ui-registry — non-destructive token bridge for Arc UI (MIT) */
:root {
  --background: var(--canvas, #fcfcfc);
  --surface-raised: var(--raised, var(--surface, #ffffff));
  --surface-muted: var(--board, #f4f4f6);
  --foreground: var(--ink, #141413);
  --text-secondary: var(--ink-2, #4d515b);
  --text-muted: var(--ink-3, var(--ink-2, #6b7280));
  --border: var(--hairline, #e4e4e7);
  --border-subtle: var(--hairline, #ececee);
  --border-strong: var(--edge, var(--hairline, #d4d4d8));
  --accent: ${accent};
  --accent-strong: var(--blue-hover, var(--ink, #111318));
  --accent-foreground: ${accentFg};
  --danger: var(--status-stopped-fg, #dc2626);
  --danger-foreground: #ffffff;
  --success: var(--dot-green, #15803d);
  --focus-outline: var(--blue, #2563eb);
  --control-height-sm: 32px;
  --radius-control: var(--radius-card, 9px);
  --radius-pill: 9999px;
  --space-2: 8px;
  --space-3: 12px;
  --text-sm: 0.8125rem;
  --font-body: var(--font-sans, system-ui, sans-serif);
  --tracking-body: 0em;
  --shadow-resting: var(--elev-card, 0 1px 2px rgba(16, 24, 40, 0.05));
  --duration-fast: var(--dur-press, 150ms);
  --duration-standard: var(--dur-reveal, 180ms);
  --ease-standard: var(--ease-house, cubic-bezier(0.23, 1, 0.32, 1));
}

@media (max-width: 639px), (pointer: coarse) {
  :root {
    --control-height-sm: 44px;
  }
}

/* Guarantee visible keyboard-only focus ring (>= 3:1 contrast) across Arc controls */
[data-copy-state]:focus-visible,
[data-face] button:focus-visible {
  outline: 2px solid var(--focus-outline);
  outline-offset: 2px;
}
`;
}

function buildIllosBridgeCss(preset) {
  const accent = preset === "ergon" ? "var(--blue, #1d4ed8)" : "var(--blue, #1daf9c)";
  return `/* Generated by ui-registry — non-destructive token bridge for Illos Free SVGs (https://illos.dev/license) */
:root {
  --illos-ground: var(--surface, var(--canvas, #ffffff));
  --illos-ink: var(--ink, #141413);
  --illos-line: var(--ink-2, #4d515b);
  --illos-faint: var(--hairline, #e4e4e7);
  --illos-accent: ${accent};
  --illos-accent-dim: color-mix(in oklab, ${accent} 32%, var(--surface, #ffffff));
  --illos-alert: var(--status-stopped-fg, #dc2626);
  --illos-dark: var(--ink, #141413);
  --illos-if-surface: var(--board, #f4f4f6);
  --illos-if-raised: var(--surface, #ffffff);
  --illos-if-line: var(--hairline, #d6d6d9);
  --illos-if-muted: var(--ink-3, var(--ink-2, #71717a));
  --illos-if-bar: var(--track, var(--hairline, #e4e4e7));
  --illos-if-cursor: var(--ink, #141413);
  --illos-if-cursor-edge: var(--surface, #ffffff);
  --illos-ramp-1: color-mix(in oklab, ${accent} 78%, var(--ink, #141413));
  --illos-ramp-2: ${accent};
  --illos-ramp-3: color-mix(in oklab, ${accent} 62%, var(--surface, #ffffff));
  --illos-ramp-4: color-mix(in oklab, ${accent} 22%, var(--surface, #ffffff));
  --illos-mark: ${accent};
  --illos-spark: var(--ink, #141413);
}
`;
}

function rewriteIllosComponent(content) {
  let out = content.replace(/^["']use client["'];\s*\n+/m, "");
  out = out.replace(
    /useEffect\(\(\)\s*=>\s*\(ref\.current\s*\?\s*playOnce\(ref\.current\)\s*:\s*undefined\),\s*\[\]\);\s*\n\s*return\s*<div ref=\{ref\} className=\{className\} style=\{\{\s*"--illos-play":\s*"paused",\s*\.\.\.style\s*\}\s*as CSSProperties\}\s*dangerouslySetInnerHTML=\{\{\s*__html:\s*SVG\s*\}\}\s*\/>;/m,
    `useEffect(() => {
    const host = ref.current;
    if (!host) return;
    const parsed = new DOMParser().parseFromString(SVG, "image/svg+xml");
    const svgEl = parsed.documentElement;
    if (svgEl && svgEl.tagName.toLowerCase() === "svg") {
      host.replaceChildren(document.importNode(svgEl, true));
    }
    const stop = playOnce(host);
    return () => {
      stop?.();
      host.replaceChildren();
    };
  }, []);
  return <div ref={ref} className={className} style={{ "--illos-play": "paused", ...style } as CSSProperties} />;`
  );
  if (out.includes("dangerouslySetInnerHTML")) {
    throw new Error("Could not cleanly rewrite Illos dangerouslySetInnerHTML mount; aborting unsafe write.");
  }
  return out;
}

function rewriteSource(relPath, content) {
  if (!relPath.endsWith(".ts") && !relPath.endsWith(".tsx")) {
    return content;
  }
  let out = content.replace(/^["']use client["'];\s*\n+/m, "");
  out = out.replace(/from\s+["'](?:\.\.\/)+lib\//g, 'from "./lib/');
  out = out.replace(/from\s+["']@\/registry\/lib\//g, 'from "./lib/');
  out = out.replace(/from\s+["']@\/lib\//g, 'from "./lib/');
  return out;
}

function targetRelPath(srcPath) {
  if (srcPath === "registry/motion-tokens.ts") return "lib/motion-tokens.ts";
  if (srcPath === "lib/motion-tokens.ts") return null; // replaced by canonical lib/motion-tokens.ts
  if (srcPath.startsWith("lib/")) return srcPath;
  const compMatch = srcPath.match(/^registry\/(?:components|blocks)\/[^/]+\/(.+)$/);
  if (compMatch) return compMatch[1];
  const flatMatch = srcPath.match(/^registry\/(.+)$/);
  if (flatMatch) return flatMatch[1];
  return path.basename(srcPath);
}

async function cmdSearch(args) {
  let jsonFlag = false;
  let refreshFlag = false;
  let sourceFilter = null;
  let themeFilter = null;
  const rawTerms = [];
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (a === "--json") jsonFlag = true;
    else if (a === "--refresh") refreshFlag = true;
    else if (a === "--source" && args[i + 1]) sourceFilter = args[++i].toLowerCase().replace(/^@/, "");
    else if (a === "--theme" && args[i + 1]) themeFilter = args[++i].toLowerCase();
    else if (!a.startsWith("-")) rawTerms.push(a);
  }
  const terms = rawTerms.join(" ").trim();
  if (!terms) {
    console.error("Usage: ui-registry search <query> [--source arc|bencho|illos] [--theme shader|hud|isometric|interface] [--json] [--refresh]");
    process.exit(2);
  }
  for (const checkStr of [terms, themeFilter].filter(Boolean)) {
    const blocked = checkBlockedQuery(checkStr);
    if (blocked.blocked) {
      const payload = { error: "BLOCKED_PAID_OR_NONCOMMERCIAL", ...blocked };
      console.error(jsonFlag ? JSON.stringify(payload, null, 2) : `BLOCKED (${blocked.source}): ${blocked.reason}`);
      process.exit(1);
    }
  }
  const wantArc = !sourceFilter || sourceFilter === "arc" || sourceFilter === "uiarc";
  const wantBencho = !sourceFilter || sourceFilter === "bencho" || sourceFilter === "bencho-mit";
  const wantIllos = !sourceFilter || sourceFilter === "illos";

  const words = terms.toLowerCase().split(/\s+/).filter(Boolean);
  const arcHits = wantArc
    ? ((await loadArcRegistry(refreshFlag)).items || [])
        .filter((it) => {
          const hay = `${it.name} ${it.title || ""} ${it.description || ""} ${(it.categories || []).join(" ")}`.toLowerCase();
          return words.every((w) => hay.includes(w));
        })
        .map((it) => ({
          source: "@uiarc",
          name: it.name,
          type: it.type,
          title: it.title,
          description: it.description,
          dependencies: it.dependencies || [],
          license: "MIT",
        }))
    : [];
  const benchoHits = wantBencho
    ? BENCHO_MIT_FREE.filter((b) => words.every((w) => `${b.name} ${b.title} ${b.description}`.toLowerCase().includes(w))).map((b) => ({
        source: "@bencho-mit",
        ...b,
      }))
    : [];
  const illosHits = wantIllos
    ? (await loadIllosCatalog(refreshFlag))
        .filter((it) => (!themeFilter || it.themeSlug === themeFilter) && words.every((w) => `${it.id} ${it.name} ${it.theme} ${it.sentence} ${it.size}`.toLowerCase().includes(w)))
        .map((it) => ({
          source: "@illos",
          name: it.id,
          type: `illustration (${it.theme}, ${it.size})`,
          title: it.name,
          description: it.sentence,
          dependencies: [],
          license: "Illos Free (commercial, no credit)",
        }))
    : [];

  const results = [...arcHits, ...benchoHits, ...illosHits];
  if (jsonFlag) {
    console.log(JSON.stringify({ query: terms, count: results.length, results }, null, 2));
    return;
  }
  console.log(`Found ${results.length} free registry matches for "${terms}":`);
  for (const r of results.slice(0, 30)) {
    const deps = r.dependencies?.length ? ` [${r.dependencies.join(", ")}]` : "";
    console.log(`- ${r.source}/${r.name} (${r.license})${deps}: ${r.title} — ${r.description}`);
  }
}

async function cmdInspect(args) {
  const jsonFlag = args.includes("--json");
  const refreshFlag = args.includes("--refresh");
  const id = args.find((a) => !a.startsWith("-"));
  if (!id) {
    console.error("Usage: ui-registry inspect <id|@illos/<theme>/<slug>> [--json]");
    process.exit(2);
  }
  const blocked = checkBlockedQuery(id);
  if (blocked.blocked) {
    console.error(`BLOCKED (${blocked.source}): ${blocked.reason}`);
    process.exit(1);
  }

  const illosRef = parseIllosId(id);
  if (illosRef) {
    const freeCatalog = await loadIllosCatalog(refreshFlag);
    const meta = freeCatalog.find((it) => it.id === illosRef.fullId);
    if (!meta) {
      const payload = {
        error: "BLOCKED_PRO_ILLUSTRATION",
        id: illosRef.fullId,
        reason: "Not in Illos 83 free spot catalog (paid Pro $69 or non-existent). Never copy Pro previews.",
      };
      console.error(jsonFlag ? JSON.stringify(payload, null, 2) : `BLOCKED_PRO_ILLUSTRATION (@illos/${illosRef.fullId}): ${payload.reason}`);
      process.exit(1);
    }
    const data = await fetchJson(ILLOS_ITEM_URL(illosRef.theme, illosRef.slug));
    const cssVars = new Set();
    let bytes = 0;
    for (const f of data.files || []) {
      bytes += Buffer.byteLength(f.content || "", "utf8");
      for (const m of (f.content || "").matchAll(/var\((--illos-[a-zA-Z0-9-]+)/g)) cssVars.add(m[1]);
    }
    if (jsonFlag) {
      console.log(JSON.stringify({
        source: "@illos",
        id: meta.id,
        theme: meta.theme,
        name: meta.name,
        sentence: meta.sentence,
        size: meta.size,
        page: meta.page,
        bytes,
        files: (data.files || []).map((f) => f.path),
        cssVars: [...cssVars].sort(),
        license: "Illos Free (https://illos.dev/license)",
      }, null, 2));
      return;
    }
    console.log(`@illos/${meta.id} (${meta.theme} · ${meta.size}, Illos Free) — ${meta.name}`);
    console.log(`Sentence: ${meta.sentence}`);
    console.log(`Page: ${meta.page}`);
    console.log(`Component size: ${bytes} bytes`);
    console.log(`css vars: ${[...cssVars].sort().join(", ") || "none"}`);
    console.log(`License: https://illos.dev/license (commercial OK, no credit required)`);
    return;
  }

  const cleanId = id.replace(/^@uiarc\//, "");
  const data = await fetchJson(UIARC_ITEM_URL(cleanId));
  const cssVars = new Set();
  for (const f of data.files || []) {
    if (f.path?.endsWith(".css")) {
      for (const m of (f.content || "").matchAll(/var\((--[a-zA-Z0-9-]+)/g)) cssVars.add(m[1]);
    }
  }
  if (jsonFlag) {
    console.log(JSON.stringify({
      name: data.name,
      type: data.type,
      title: data.title,
      description: data.description,
      dependencies: data.dependencies || [],
      registryDependencies: data.registryDependencies || [],
      files: (data.files || []).map((f) => f.path),
      cssVars: [...cssVars].sort(),
      license: "MIT",
    }, null, 2));
    return;
  }
  console.log(`${data.name} (${data.type}, MIT) — ${data.title}`);
  console.log(`Description: ${data.description}`);
  console.log(`npm deps: ${(data.dependencies || []).join(", ") || "none"}`);
  console.log(`registryDeps: ${(data.registryDependencies || []).join(", ") || "none"}`);
  console.log(`files: ${(data.files || []).map((f) => f.path).join(", ")}`);
  console.log(`css vars: ${[...cssVars].sort().join(", ") || "none"}`);
}

async function cmdVendor(args) {
  let dest = null;
  let bridgePreset = "house";
  const ids = [];
  for (let i = 0; i < args.length; i++) {
    if (args[i] === "--dest" && args[i + 1]) {
      dest = path.resolve(args[++i]);
    } else if (args[i] === "--bridge-tokens" && args[i + 1]) {
      bridgePreset = args[++i];
    } else if (!args[i].startsWith("-")) {
      ids.push(args[i]);
    }
  }
  if (!dest || ids.length === 0) {
    console.error("Usage: ui-registry vendor <id|@illos/<theme>/<slug>...> --dest <dir> [--bridge-tokens house|open-ro|ergon|theme]");
    process.exit(2);
  }
  for (const id of ids) {
    const blocked = checkBlockedQuery(id);
    if (blocked.blocked) {
      console.error(`BLOCKED (${blocked.source}): ${blocked.reason}`);
      process.exit(1);
    }
  }

  const illosIds = [];
  const arcIds = [];
  for (const id of ids) {
    const parsedIllos = parseIllosId(id);
    if (parsedIllos) illosIds.push(parsedIllos);
    else arcIds.push(id.replace(/^@uiarc\//, ""));
  }

  fs.mkdirSync(dest, { recursive: true });
  const written = [];
  const allDeps = new Set();
  const vendoredItems = [];

  if (arcIds.length > 0) {
    const visited = new Set();
    const queue = [...arcIds];
    while (queue.length > 0) {
      const cur = queue.shift();
      if (!cur || visited.has(cur)) continue;
      visited.add(cur);

      const url = cur.startsWith("http") ? cur : UIARC_ITEM_URL(cur);
      const item = await fetchJson(url);
      vendoredItems.push({ name: item.name, source: url, license: "MIT", dependencies: item.dependencies || [] });
      for (const d of item.dependencies || []) allDeps.add(d);

      for (const dep of item.registryDependencies || []) {
        const depId = dep.startsWith("http") ? dep.replace(/^.*\/([^/]+)\.json$/, "$1") : dep;
        if (!visited.has(depId)) queue.push(depId);
      }

      for (const f of item.files || []) {
        const rel = targetRelPath(f.path);
        if (!rel) continue;
        const outPath = path.join(dest, rel);
        fs.mkdirSync(path.dirname(outPath), { recursive: true });
        fs.writeFileSync(outPath, rewriteSource(rel, f.content || ""), "utf8");
        written.push(path.relative(dest, outPath));
      }
    }

    const bridgePath = path.join(dest, "arc-bridge.css");
    fs.writeFileSync(bridgePath, buildBridgeCss(bridgePreset), "utf8");
    written.push("arc-bridge.css");
  }

  if (illosIds.length > 0) {
    const freeCatalog = await loadIllosCatalog();
    for (const ref of illosIds) {
      const meta = freeCatalog.find((it) => it.id === ref.fullId);
      if (!meta) {
        console.error(`BLOCKED_PRO_ILLUSTRATION (@illos/${ref.fullId}): Not in Illos 83 free spot catalog (paid Pro $69 or invalid).`);
        process.exit(1);
      }
      const url = ILLOS_ITEM_URL(ref.theme, ref.slug);
      const item = await fetchJson(url);
      vendoredItems.push({
        name: `illos/${ref.fullId}`,
        source: url,
        page: meta.page,
        license: "Illos Free (https://illos.dev/license)",
        dependencies: [],
      });
      for (const f of item.files || []) {
        const fileName = path.basename(f.path || `${ref.slug}.tsx`);
        const outPath = path.join(dest, fileName);
        fs.writeFileSync(outPath, rewriteIllosComponent(f.content || ""), "utf8");
        written.push(path.relative(dest, outPath));
      }
    }

    const illosBridgePath = path.join(dest, "illos-bridge.css");
    fs.writeFileSync(illosBridgePath, buildIllosBridgeCss(bridgePreset), "utf8");
    written.push("illos-bridge.css");
  }

  const provPath = path.join(dest, "PROVENANCE.json");
  let existing = { items: {} };
  if (fs.existsSync(provPath)) {
    try { existing = JSON.parse(fs.readFileSync(provPath, "utf8")); } catch { /* reset */ }
  }
  existing.registry = illosIds.length > 0 && arcIds.length === 0 ? ILLOS_CATALOG_URL : UIARC_INDEX_URL;
  existing.license = illosIds.length > 0 && arcIds.length === 0 ? "Illos Free (https://illos.dev/license)" : "MIT";
  existing.bridgePreset = bridgePreset;
  existing.updatedAt = new Date().toISOString();
  existing.items = existing.items || {};
  for (const it of vendoredItems) existing.items[it.name] = it;
  fs.writeFileSync(provPath, JSON.stringify(existing, null, 2) + "\n", "utf8");

  console.log(JSON.stringify({
    ok: true,
    dest,
    bridgePreset,
    items: vendoredItems.map((i) => i.name),
    npmDependencies: [...allDeps].sort(),
    filesWritten: [...new Set(written)].sort(),
  }, null, 2));
}

const [cmd, ...rest] = process.argv.slice(2);
try {
  if (cmd === "search") await cmdSearch(rest);
  else if (cmd === "inspect") await cmdInspect(rest);
  else if (cmd === "vendor") await cmdVendor(rest);
  else {
    console.log("Usage:\n  ui-registry search <query> [--source arc|bencho|illos] [--theme shader|hud|isometric|interface] [--json]\n  ui-registry inspect <id|@illos/<theme>/<slug>> [--json]\n  ui-registry vendor <id|@illos/<theme>/<slug>...> --dest <dir> [--bridge-tokens house|open-ro|ergon|theme]");
    process.exit(cmd ? 2 : 0);
  }
} catch (err) {
  console.error("ui-registry error:", err.message);
  process.exit(1);
}
