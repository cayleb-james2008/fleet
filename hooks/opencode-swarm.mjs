// Legacy shim: canonical bridge lives in the opencode-plugin package
// (src/opencode-swarm.mjs) so config-listed loading through the plugins
// symlink stays self-contained. Tests importing this path get the same code.
export * from "../opencode-plugin/src/opencode-swarm.mjs";
