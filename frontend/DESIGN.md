# Fleet v2.0.0 Design Notes

- **6-Tab Command Surface**: `Overview`, `Board`, `Ranks`, `Graph`, `Harness`, and `Git` accessible via single-row underline `role="tablist"` with roving `ArrowLeft`/`ArrowRight`/`Home`/`End` focus and `1`–`6` keyboard shortcuts.
- **Pixel Rank Characters**: Deterministic `crispEdges` SVG avatars in `frontend/src/components/RankAvatar.tsx` for `Commander` (crown), `Knight` (plumed helm), `Sentinel` (shield & crest), `Scout` (hooded ranger), and `Tactician` (scholar circlet), paired with the `BastionGate` citadel graphic in `Graph`.
- **Theme & Typography**: `Geist` UI sans and `Geist Mono` (`tabular-nums`) bundled as local WOFF2 assets; explicit `color-scheme`, `accent-color`, and standard `scrollbar-color` theming; light default with Light/Dark selection strictly inside **Settings**; monochrome ink primary buttons (`#111318` / `#F3F4F6`) and >=12px readable secondary text.
- **Zero-Telemetry Runtime**: Served directly over loopback by `sidecars/fleet_pane/server_core.mjs` (`Host` and `Origin` validated) with an offline `dist-live-web/index.html` simulator bundle.
