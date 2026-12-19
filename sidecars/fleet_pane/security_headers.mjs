/**
 * Single source of truth for security headers on every Fleet pane response:
 * the standalone bootstrapper (main.mjs), the standalone router and the
 * Antigravity SidecarApp (server_core.mjs).
 *
 * CSP rationale:
 * - The built pane is one self-contained HTML file with an inline theme script,
 *   inline module bundle and inline <style>, so script-src/style-src keep
 *   'unsafe-inline' alongside 'self'.
 * - default-src 'none' fails closed; every capability the pane uses is listed
 *   explicitly: same-origin fetch/SSE ('self'), self-hosted fonts, same-origin
 *   /preload.js and screenshots, plus the inline data: SVG favicon.
 * - frame-src/child-src 'none' stop the pane embedding other documents.
 *   frame-ancestors is intentionally omitted because Antigravity embeds the
 *   sidecar pane inside its host frame; 'none' would block the pane itself.
 */
export const SECURITY_HEADERS = Object.freeze({
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'no-referrer',
  'Content-Security-Policy':
    "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-src 'none'; child-src 'none'; object-src 'none'; base-uri 'none'; form-action 'self'",
});
