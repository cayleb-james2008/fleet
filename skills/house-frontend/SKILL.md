---
name: house-frontend
description: Build or restyle an app screen (dashboard, tool, settings, table, form, chart) from the user's own chosen component libraries, measurements and starter app. Not for marketing pages or games.
---

# House frontend

All their apps are made from the same libraries, tokens and parts, and no two look alike. If their vault has `notes/looks.md`, read it before the first screen: it is what they said about looks, in their own words.

- **A new app:** copy `starter/` (React, Tailwind, every library below installed), then `npm ci --ignore-scripts && npm run dev`. The first page is a bench that shows each part at work. Copy `references/tokens.css` to `src/tokens.css`, point the import in `src/index.css` at it, and delete `src/bench/` before it ships.
- **An app whose look they like:** keep its tokens and its arrangement and take only parts from here.

## The parts

| Library | For |
|---|---|
| Square UI (a picture kit, no code) | the main feel; measured in `references/square-ui-spec.md` and `references/tokens.css` |
| COSS UI | inputs, buttons, tabs, tables, badges |
| Motion Primitives | small movements that answer: a card that opens, a number that rolls, a highlight that glides |
| Cult UI | cards that open with a spring, one live sentence (Dynamic Island) |
| Kibo UI | boards, time lines, calendars, pills |
| Tremor | charts, rings, bar lists |
| Vaul and Sonner | drawers on a phone, short notices |
| Motion | things that move, reorder or glide |
| Geist, Geist Mono | words; numbers, ids and times |

Which part for which need: `references/components.md`. Install lines, versions, licences and traps: `references/stack.md`. Take the library's own part: a dialog, tabs or a notice made by hand shows.

## What makes it theirs

- **Draw the one thing only this product has,** large, as the first thing they see. A banner over a list with a rail of cards, a sidebar with tabs and a board, and the layout of the last app are out. A reference gives feel and parts, never its arrangement.
- **Answer what they came to ask** in the first screenful, at 1700x1390 and on a phone, with their real data, or with "example data" written inside the picture.
- Soft, nested, hairline, calm, and rich in parts: tags, status dots, faces, progress, counts, a search with its key. Cards are never only text, rows never five of the same, no card inside a card.
- Light first; dark is a full second theme, chosen only in Settings. Main buttons in ink. One accent of the product's own, for focus, selection and what is live. No gradients, glass, glows, emoji or spaced capitals.
- What is read is 14 px or larger, nothing is under 12. Controls in one row share one height, labels sit in the middle, padding is the same on both sides.
- Every control answers hover, press and focus, and does something. What changes moves, with a cause and the values in `src/motion.ts`; loops only on work that is running; nothing plays when a page opens or on a key pressed a hundred times a day; still for people who asked for less motion.

Done when `fleet look` is clean in both sizes and both themes and you have clicked everything yourself.
