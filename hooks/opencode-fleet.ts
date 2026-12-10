// Legacy entry shim: the canonical OpenCode server part lives in the
// opencode-plugin package (src/index.ts + src/opencode-swarm.mjs), which is
// self-contained so config-listed loading through the plugins symlink works.
export { default } from "../opencode-plugin/src/index.ts";
