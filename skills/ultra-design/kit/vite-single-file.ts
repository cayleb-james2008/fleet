// vite-single-file.ts (ultra-design kit): after `vite build`, inline the script and the stylesheet into ONE html page
// (fonts come inline through build.assetsInlineLimit) and apply the two Tailwind 4 output fixes Hallmark sloplint needs:
//   1. `--tw-ring-offset-color:#fff` is a fixed literal in Tailwind's base rule that no app CSS can reach; it becomes the
//      surface token (Hallmark gate 48, no raw white).
//   2. The bare `.transition{}` utility rule is dropped. Tailwind emits it because the word `transition` appears in scanned
//      source (motion's `transition={...}` prop), not because an element uses it, and merged into the focus-ring override it
//      fades focus rings (Hallmark gate 15). This is safe only while no rendered element has class="transition";
//      `kit/probe.mjs` fails if one does.
// Copy this file into the app's frontend/ (apps carry their own copies of the parts they use), then in vite.config.ts:
//   import { singleFile } from "./vite-single-file";
//   plugins: [react(), tailwindcss(), singleFile({ out: "../assets/index.html", stamp: "/* Hallmark · ... */" })],
//   build: { assetsInlineLimit: 100_000_000, cssCodeSplit: false, modulePreload: false },
// Options: out = one path or several, relative to the Vite root; stamp = the Hallmark stamp, written as the first line of the
// page CSS (the lint reads that line; the minifier drops comments, so it is added here); surface = the token for the ring
// offset (default var(--surface)); replace = extra [pattern, text] pairs one app needs, applied last.
import fs from "node:fs";
import path from "node:path";
import type { Plugin } from "vite";

export function singleFile(o: { out: string | string[]; stamp?: string; surface?: string; replace?: [RegExp, string][] }): Plugin {
  let root = "", dist = "";
  return {
    name: "single-file",
    apply: "build",
    enforce: "post",
    configResolved(c) {
      root = c.root;
      dist = path.resolve(c.root, c.build.outDir);
    },
    closeBundle() {
      const read = (f: string) => fs.readFileSync(path.join(dist, f.replace(/^\.?\//, "")), "utf8");
      let html = read("index.html")
        .replace(/<script[^>]*src="([^"]+)"[^>]*><\/script>/g, (_m, src) => `<script type="module">${read(src).replace(/<\/script/gi, "<\\/script")}</script>`)
        .replace(/<link[^>]*rel="stylesheet"[^>]*href="([^"]+)"[^>]*>/g, (_m, href) => `<style>${o.stamp ? o.stamp + "\n" : ""}${read(href)}</style>`)
        .replace(/--tw-ring-offset-color:\s*#fff\b/g, () => `--tw-ring-offset-color:${o.surface ?? "var(--surface)"}`)
        .replace(/\.transition\{[^}]*\}/g, "");
      for (const [re, s] of o.replace ?? []) html = html.replace(re, s);
      for (const f of [o.out].flat()) {
        const p = path.resolve(root, f);
        fs.mkdirSync(path.dirname(p), { recursive: true });
        fs.writeFileSync(p, html);
        console.log(`single file: ${p} (${(html.length / 1024).toFixed(0)} kB)`);
      }
    },
  };
}
