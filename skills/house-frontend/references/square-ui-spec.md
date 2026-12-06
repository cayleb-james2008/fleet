<!-- The owner's own study notes and measurements of the Square UI kit's public preview pictures, copied into the skill on 2026-11-10 from his study folder so the skill carries its own provenance. Words and numbers only: no kit artwork, picture or file. Two sample strings from the previews (an amount, two sidebar labels) were reworded as descriptions when copied. "SPEC" in tokens.css and the other references means this file. -->

# Square UI look: pattern spec

Source: four readers' notes on 41 preview images, plus one image I opened (the Kanban screen) to confirm. Almost every screen is on the same light canvas. The notes end mid-sentence in the checkout screen, so the checkout input notes are partial. Scale: the kits are 2x to 3x exports. 1x CSS values below are ESTIMATED by dividing displayed px (Kanban x0.72, chat x0.77, palette x0.54). Treat sizes as +/-1px.

## 1. What makes it read as crafted (most important first)
1. **Three-tone surface stack, no heavy borders.** Page `#f0f2f5`, board/selected fill `#f5f7fa`, cards and chrome white. Separation comes from tint plus 1px hairlines.
2. **Big, nested radii.** Shell about 40px, panels 24-28, controls 8-10, chips 6, pills 999. Inner radii are clearly smaller than outer ones so everything nests concentrically.
3. **Only weights 400 and 500 in app UI.** Hierarchy comes from three text greys and size. Marketing headings use 600 with -0.02em tracking.
4. **Tint-on-tint tag pills.** One hue per category, same-hue darker text, no border.
5. **Chips everywhere.** Count chips (grey rounded square), kbd chips (`⌘K`), `New` pills, `+2` overflow circles.
6. **Hairlines align.** Header bands in neighbouring columns share one y. Card footers get a full-width divider. Menu groups are split by dividers, not row borders.
7. **One icon style.** Outline icons, 1.5px stroke, round caps, grey `#828a9d`, turning blue when active. Filled glyphs appear only for logos and the info/play glyphs.
8. **Diffuse shadows only on floating things.** The shell gets a huge, low-opacity shadow; cards get almost none; only the dragged card gets a visible lift.
9. **Avatars carry life.** Stacked with 2px white rings, pastel studio backgrounds, status dots and brand badges. Avatars and icon discs share one axis.
10. **Quiet active states.** White raised pill on a grey track, tinted row plus blue icon, 2px underline flush on the hairline. State is shown in the picture (drag ghost, dashed slot, hover tint inset from the card edge).

## 2. Tokens (light). "M" = MEASURED, "E" = ESTIMATED
| Role | Value |
|---|---|
| Page canvas | `#f0f2f5` M (all readers agree) |
| Board / selected row / incoming bubble | `#f5f7fa` M (menu sheets show `#f4f5f9`/`#f6f8fa`) |
| Surface | `#ffffff` M |
| Hairline | `#e3e7eb` M. Readers sampled `#e2e7ed`, `#e7eaed`, `#eceff5`; pick one |
| Track / count chip / neutral disc | `#eceff5` M |
| Text primary | `#13151a` M |
| Text secondary | `#697289` M (also `#6b7385`, `#6e737f`) |
| Placeholder / section label | `#858c9d` M (tokens.css uses a darker `#6c717f` for 4.5 to 1; reconcile.md item 13) |
| Icon stroke | `#828a9d` M (`#898f9f` in menus) |
| Disabled | `#c3c7ce` M |
| Accent blue | `#1562fc` M. Samples ranged `#1461fc`-`#1b64fa`; Kanban read `#1a6cf2`; one signup sheet read `#177efa` |
| Near-black button | `#14161b`-`#20242b` M (disagreement, see Do not) |
| Status dots | green `#4dc296`, blue = accent, red-orange `#bd411d`, clay `#c58e76` (all M). Avatar online `#31b88a` M; away amber `#f5a524` E; unread red `#d13143` M |
| Timeline discs | neutral `#edeff2`, blue `#56a7ff`, amber `#f2b425`, mint `#3bdab9` (M) |

**Tags (fill / text, M unless noted):** Planning/Sales `#faf4df`/`#bd411d`; Operations `#dcf3f5`/`#1a6cf2`; Design `#f5e6f8`/`#bb2b74`; UI/UX, Research `#f5e6f8`/`#6e1ed8`; App, Marketing `#dcf3f5`-ish mint/`#097c6d`; Development `#efddde`/`#84255e`; CRM, Feedback `#eceff5`/`#333642`; Social media light blue/blue (E). Status pills: Active/New `#dcf7e9`/`#087d58`; Pro `#f8e2ef`/`#903632`; Inactive `#ecedef`/`#454751`. Initial avatars: `#f7dada`/`#903632`, `#e4e2fb`/`#5520b8`, `#cfedf8`/blue, `#e2e7ed`/`#454751`. Avatar photo backdrops are flat pastels (`#ffd8c4`, `#cdceff`, `#c4ddff`, `#c4efd7`).

**Radii (1x E):** shell 40; panel 24-28; dialog 20; card 8-9 (displayed 12); input/button 9-10 (marketing 8; signup form pill); segmented track 9, active segment 6; count chip 6; kbd chip 6; menu 28 with row 14; tag/pill 999.
**Shadows:** shell `0 40px 100px rgba(16,24,40,.10)` E; card `0 1px 2px rgba(16,24,40,.04)` E; raised segment/button `0 1px 2px rgba(16,24,40,.08)`; dragged card `0 9px 24px rgba(16,24,40,.12)` E; primary blue button gets an inner top highlight and blue-tinted shadow (E).
**Spacing:** 4px unit E. Common values 4, 8, 12, 16, 20, 24.
**Type (1x E):** one Inter-style sans. 11px uppercase labels (+0.04-0.06em), 12px tags/descriptions, 14-15px row and tab labels, 15-16px card titles, 20px dialog/page titles. Weights 400/500 (600 for marketing headings).

**Dark column: no dark screen was seen.** The only dark items are a black avatar tile and the near-black buttons. DERIVED dark column: page `#0e1013`, board `#12151a`, surface `#181b21`, hairline `#272b34`, track/chip `#20242c`, text `#eceef2`, secondary `#9aa1b2`, icon `#7c8496`, accent `#4a86ff`. Tags: hue at about 16% alpha on surface with lightened text. Use hairlines instead of shadows.

## 3. The shell
- **Shell:** one white container, radius about 40, no border, big soft shadow, floating on the page canvas. Columns split by 1px hairlines.
- **Icon rail (~40px):** logo disc (green, white bolt) at top, outline icons about 16px on a 42px pitch, dividers between groups, help icons and a round avatar at the bottom. Active item = `#f5f7fa` rounded tile plus 6px red dot. (Chat variant: square app tiles, active one gets a 2px blue ring with a 2px white gap, plus a 17px blue badge.)
- **Sidebar (~260px):** search field with `⌘K`, uppercase section labels (such as a projects label and a favourites label), rows about 39px high, radius 8, icon + label, active row `#f5f7fa` with a blue outline star. Divider between groups. User card at the bottom (avatar, name, email, kebab).
- **Top bar (~80px, hairline below):** wide search (about 320px), then gear, bell with red dot and white ring, and an avatar+chevron pill.
- **Tabs:** Overview, Tasks (active), Timeline, Notes, Calendar, Team. 15px; active `#13151a` weight 500 with a 2px blue underline spanning the tab width and sitting on the hairline; inactive secondary grey. Gap about 24px. Right end: avatar stack, `+2` chip, square `+` button.
- **Toolbar:** segmented view switch at left, `Filter` button at right.

## 4. Components
- **Search field:** white, 1px hairline, radius 9, height about 36-40, magnifier 16px, placeholder `#697289`, right `⌘K` kbd chip (about 24x17, `#f5f7fa`, radius 6, 9px text). Palette variant: input row 56px with caret, chip `⌘/`. Focus: blue 1px ring (checkout shows `#1464fc`).
- **Tab with count chip:** label + 8px gap + 20px square chip (`#eceff5`, radius 6, 11px/500). Active underline hugs the tab. The palette uses a slate underline instead of blue.
- **Segmented switch:** track `#eceff5`, radius 9, 3px padding; segments each have a 16px outline icon + label. Active = white pill, radius 6, small shadow, dark text; inactive grey text and icon. Pricing Monthly/Annual uses a full-round track.
- **Buttons:** primary blue (white 500 text, radius 8-10, optional trailing north-east arrow); dark (`#14161b`, same shape; Subscribe, Register); secondary white with 1px hairline and `0 1px 2px` shadow; icon button 28-40px square, radius 8-10, tinted `#eceff5` or bordered; pill CTA on pricing/signup. Disabled: grey stroke `#b9bec9`. Hover/pressed not shown; ESTIMATED as a 1-step darker fill.
- **Tag pill:** height 22, padding 0 10, 12px/500, 8px gap, max two per card.
- **Status dot:** 8px circle before the column name. Avatar status dot 10px with a 2px white ring. Notification dot 8px red with white ring.
- **Count chip:** see tab chip. Variants: white with 1px border (nav row count, `+24`), pill `New` (white, 1px border, 11px).
- **Avatar:** 24/32/44px circles; stack overlaps 8-10px with 2px white ring; overflow `+2` circle is `#eceff5` with blue text. The add-member button is a dashed circle in chat. Brand badge sits bottom-right with a 2px ring.
- **Progress:** subtask chip `2/4` (height 30, radius 6, 1px border, checklist glyph, 12px). Bars: 3px track `#e3e7eb` with blue fill and a 12px knob plus a dark `#1b1e24` value tooltip (pricing slider). Voice-message pill fills the played part `#d1e7fa`. Ring: 60% donut (hero preview).
- **Card:** white, radius 9, padding 16. Order: tags, title (15/500), description (12/400 secondary, up to 3 lines), subtask chip, full-width hairline, footer (avatars left; comment and clip counts right, 13px, 16px icons). Drag state: lifted shadow, ghost slot left behind as a 1.5px dashed `#c9cdd8` rounded rectangle, the card below dimmed with a light wash.
- **Board column:** about 245px wide, 16px gutter. Header = dot, name (15/500), count chip, kebab at far right; below it a full-width white `+` bar (36px, radius 8) then cards 9px apart.
- **Table row (shown in hero/signup previews only):** header band `#f6f8fb`, radius 8, 10-11px uppercase labels; rows about 35px with hairlines; cells = 20px avatar/logo + 14px name, mono-looking amount, status pill with tiny check/arrow glyph. Compare table: cells use dark check or grey x; the featured column has a faint tint.
- **Stat tile:** label small secondary, big number 500 weight (dashboard (a currency amount with cents), marketing numbers 36-52px), `+13%` mini chip.
- **Charts:** bars `#d1d5da` with one active bar in blue plus a dark tooltip; two-segment donut gauge with rounded caps, 14px thick, centred total; tab toggles `This Month / This year`. No line charts were reported.
- **Menu:** white, radius 28 outer and 14 inner rows, soft shadow, no border. Group titles lighter than items. Selected row = `#f8fafc` fill plus right check. Icon+label rows with trailing kbd hints (`⌘E`), count chip or `New` pill. Dividers between groups. Hover = tint inset from the card edge. Toggle 31x18 for Dark Mode.
- **Dialog:** white, radius 20, hairline border, large shadow. Header: 36px grey disc icon + title (20/500) + secondary subtitle + close X. Body: labelled fields (15/500) with info icons, chip inputs with grey round x-badges. Footer buttons radius 10: primary blue, secondary white, one near-black for contrast.
- **Command palette:** stacked sections split by hairlines (input / tabs / Recent / action rows / footer hint bar with `Open ↵`, `Navigate`, `Actions ⌘K`). Action rows have a 39px bordered icon tile, two-line text, and `New` pill + kbd chip at right. Hovered row `#f6f8fa`, radius 10.
- **Empty and dashed:** only two dashed things were seen: the drop slot and the add-member circle. No empty-state illustrations or blank-screen screens were shown.

## 5. Do not
- Do not use bold above 500 in app UI, pure black text (`#000`), or saturated grey borders.
- Do not use thick borders or hard drop shadows on cards; use tint plus hairline.
- Do not use a coloured sidebar or a filled active tab. The active tab is an underline, not a pill.
- Do not mix radii randomly; nest them. Do not square the shell.
- Do not use a filled icon set, coloured icons, or mixed stroke widths.
- Do not use full-saturation tag fills or dark text on dark fills; tags are tint plus same-hue text.
- Do not use more than one solid accent colour per screen (blue); status dots may add green/red/clay.
- Do not draw a table with full grid lines; use row hairlines and a tinted header band.
- Do not add Tailwind-looking gradients, glass or glows to the app screens (glass appears only on marketing photo plates).

**Where readers disagree:** accent hex (see tokens); hairline grey; primary CTA is blue in app/pricing/blog but near-black on the hero, signup and Subscribe; active rail tile (tinted tile vs ring); selected list row (fill only vs fill plus 4px blue bar); active tab underline (blue vs slate); input shape (9px vs pill in signup); 1x scale (0.54-0.77).