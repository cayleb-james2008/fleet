# Composing from scratch

The house has a feel, a set of parts, a bench that shows the parts at work, and a role for each library. It does not have a page layout. Every product is composed from nothing for its own job, so that two products built here share parts and tokens and never share an arrangement (`SKILL.md` rules 11 and 12, his words of 10 Nov). This file is how to compose: the questions that turn a job into an arrangement, the pairings of libraries that work, the optional house parts, and what a reference is for.

The feel stays as it was: tonal surface layering, monochrome ink primary actions (`#111318` light / `#F3F4F6` dark with subtle top specular border and `active:scale-[0.97]`), product-specific accent reserved strictly for focus rings, active selection tints, links and live indicators, light by default with dark from the same tokens (`#67` Settings-only theme switch), hairlines, nested radii, Geist with Geist Mono (`tabular-nums`) for every figure (`references/tokens.css`). The arrangement is yours, every time.

## 0. Four Material Worlds & Strict Anti-Slop Ban List (v2.0)

**Four Distinct Material Worlds (Anti-Clone Rule).** Set `data-world` on `<html>` (`references/tokens.css`) or adapt tokens so no two flagship apps share the same palette or start-screen structure:
- `claude` — Warm alabaster (`#FBF9F6` / `#F4F0EA`) / Warm charcoal (`#141311` / `#1B1916`), terracotta accent (`#C96442` / `#E07A57`).
- `codex` — Crisp architectural neutral (`#F6F7F9` / `#EFF1F5`) / Carbon (`#0D0F12` / `#13161B`), architectural indigo accent (`#4F46E5` / `#818CF8`).
- `studio` — Slate (`#F3F5F8` / `#ECEFF4`) / Obsidian (`#0B0D10` / `#111419`), studio cobalt accent (`#1562FC` / `#4A86FF`).
- `terminal` — Surgical alabaster (`#F8F9FA` / `#F1F3F5`) / True obsidian (`#08090B` / `#0E1013`), surgical teal accent (`#0D9488` / `#2DD4BF`).

**Strict Anti-Slop Ban List (zero tolerance):**
- Zero 2x2 prompt-starter card grids with colorful pastel badges.
- Zero card-in-card nesting (hairlines and tonal surface steps separate regions without nested card frames).
- Zero duplicate CTAs in the same view, and zero loud `#2563EB` blue slabs everywhere as default primary buttons.
- Zero fake numbered stepper boxes (`1. Describe | 2. Build ...`), zero tracked ALL-CAPS eyebrows above headings, zero middle-dot meta strings, zero `->` glued to buttons.
- Zero forced right sidebars cluttering empty start states.
- Zero unthemed white Sonner toasts on dark mode, and zero unthemed browser scrollbars, `::selection`, or carets.
- Role-driven library discipline: use `COSS UI` (`@base-ui/react`), `Motion`, `Motion Primitives` (live-work-only `TextShimmer`/`BorderTrail`, never static decoration), `Sonner` (theme-synced), `Vaul`, `cmdk` (`Cmd+K`), and `Cult UI` / `Kibo UI` / `Tremor` patterns ONLY where the product genuinely earns them. Zero `"Rune"` jargon (`#155`); body `>= 14px`, floor `>= 12px`.

## 1. Questions that derive an arrangement from a job

Answer these in writing, from the three lines of the job and the product's real data (`SKILL.md` step 1), before you draw a region. The answers are the arrangement; do not reach for a layout you have seen.

1. **What is the person's verb here?** Operate, watch, decide, compare, schedule, compose, triage. One verb sets which region is the largest and which is the quietest.
2. **What is the shape of the data?** The shape picks the widget, never habit.
   - Things that move through stages: Kibo kanban (`kibo-kanban`).
   - Things that occupy stretches of time or run in sequence: Kibo gantt (`kibo-gantt`); its finest unit is a day.
   - Things with a date, where the month is the map: Kibo calendar (`kibo-calendar`).
   - Many records to compare by column: COSS table (`coss-table`).
   - One quantity and its trend, or a share of a whole, or a ranked handful: Tremor spark, progress circle, category bar, bar list (`tremor-*`).
   - A short list of states or filters: Kibo pill group, COSS tabs or segmented control.
   - Something the person types into or searches: COSS input group, with the keyboard hint.
   If the data fits none of these, say so in `ROLE-COVERAGE.md` (step 2) as a gap and take the nearest part; do not invent a lookalike.
3. **What is the product's defining object, the thing only this product has?** Find it, name it in four words and draw it as itself, large, as the hero of the first screen: work in time is its time line, a share is its ring, capacity is its seats, a journey is its route. Rows or cards of identical records are not a hero; a list of the product's records is what the hero is read from, not the hero. Everything else is read only when asked and sits one layer down: a focus sheet, a drawer, a popover, an expandable tile. A hero is built from the libraries' parts and Motion (a Tremor chart, a Kibo lane, Motion springs and `layoutId` over the object's own pieces), not from a text list. When the defining object belongs to each record (a ticket's route, one per seat), draw it inside each record's tile and put the tiles on shared rows (CSS subgrid) so the same stop sits on one line across all of them; the page then reads as one drawing. On a phone the same rail lies flat inside a one-line row. A record's tile then carries a drawing, not a stack of pills and prose (this is how the fleet screen's bays are built: <author-machine>/Bay.tsx).
4. **How many real places are there to go?** From none (one surface) to many. Choose the navigation from the count and the frequency: nothing, tabs over one list, a segmented switch between views of the same data, links in a header, a dock. Never add a navigation device because the starter has one.
5. **What does the person do a hundred times a day?** That path is the fastest and quietest: keyboard first, no animation (`references/motion.md` section 2).
6. **What changes while they watch?** Only those things move: a rolling figure, a morphing label, a live sentence. A live sentence earns an island only if the product really has one.
7. **Delete a region.** If the job still works without it, it should not be there (never the hero).
8. **Where is it used?** Name the phone form of each region. The phone is not the desktop squeezed: a sheet becomes a drawer, a wide widget scrolls inside its own box, a row becomes a card.
9. **Which question of the job does each region answer, and is the answer in the first fold?** `JOB.md` lists the questions. Every one is answered inside the first screenful at 1440 by 900 and at 390 by 844, or one press from it. Mark the element that answers question N `data-answers="N"`; mark a control that opens the answer in one press `data-answers-via="N"` (a Vaul drawer, a Morphing Dialog or an Expandable). The render check fails a question with no marked element in the first screenful at either size. This replaces "what is read first", which nothing tested: a question answered by a card at the bottom of a right rail is not answered. On a phone the hero and the one thing most asked sit first; the others are one press away, not four screens down.

The output is one line, the **region map**: what sits in each region, in what proportion, and which library part carries it, for example "regions in reading order, each with its proportion and its part". Write it at the top of your plan, with the sentence of the job each region comes from and the question numbers it answers. A region with no sentence behind it is decoration; remove it.

## 2. Pairings

The libraries were chosen to be used together, each for what it is best at (`SKILL.md`, the role table). Each pairing below has a "together" specimen on the bench that shows the pairing and nothing more.

| Pairing | Use it when | How | Bench specimen |
|---|---|---|---|
| Motion under Motion Primitives and Cult UI | A folded tile reveals live numbers or labels | Cult's Expandable opens with its spring; Motion Primitives' Sliding Number and Text Morph move inside it; all of it runs on one `MotionConfig reducedMotion="user"` at the root (`src/main.tsx`) | `together-motion-under` |
| COSS UI primitives inside a Kibo UI widget | A working widget (kanban, gantt, calendar) needs compact parts | Kibo supplies the behaviour (drag, timeline, month grid); COSS supplies the count Badge, the add Button, the Avatar and the Input inside it, so the widget stays hairline and dense | `together-coss-in-kibo` |
| A Tremor chart inside a card that morphs open | A small trend should open into its fuller picture | A Motion Primitives Morphing Dialog whose trigger holds a Tremor spark and whose content holds the larger chart and a category bar | `together-tremor-morph` |
| Vaul as the phone form of a morphing dialog | Anything that opens into a detail | The house FocusSheet: one body, a Morphing Dialog from 640 px wide, a Vaul drawer with snap points below | `together-focus-sheet` |
| Motion `layoutId` with Kibo pills or COSS tabs | A highlight should travel between filters | Motion `layoutId` glides one highlight between items (`motion-layoutid`); Motion Primitives Animated Background does the same inside a segmented switch (`mp-animated-background`) | `motion-layoutid`, `mp-animated-background` |
| Sonner beside the Cult island | The product has an island | System events (something finished that the person is not looking at) speak through the island; Sonner confirms what the person just did | `cult-dynamic-island`, `sonner-toast` |

Which part wins when two libraries offer one thing is in `references/components.md`.

## 3. Optional house parts

These pieces are what the house built on the libraries, in `starter/src/chrome/` and `starter/src/parts.tsx`. They are **optional parts, not a layout**, on the bench under "House pieces". Each did a job (a place to go, a live sentence, state read before acting, an item growing into its detail, one primary action). You may delete one, and a product often should, but **only when something better for THIS product replaces what it did**; say in the region map what took its place. A piece deleted with nothing in its place is how the first from-scratch test ended as a banner, a list and a rail. Keep none of them for their own sake, and delete the files a product does not use (`scripts/role-coverage.mjs` fails a file nothing imports).

- **The dock** (`src/chrome/Dock.tsx`, `house-dock`). A floating row of four to six keys with a gliding highlight and the product's one primary action, on the Motion Primitives dock, Motion `layoutId` and the Cult texture button. Use it when the product has four to six real places and the person moves between them all day. Leave it out for a single-surface product, a product with one list, or one that already navigates by tabs. Never a key that does nothing; pad the page so it never covers content.
- **The island** (`src/chrome/Island.tsx`, `house-island`). One live sentence about the product, on Cult's dynamic island, that opens into search and commands on Ctrl+K or Cmd+K. Use it when the product has one live sentence worth keeping in view and a list worth searching. The sentence is in the product's own numbers, never its name or a greeting. Leave it out when nothing is live.
- **The instrument tile** (`src/chrome/Instrument.tsx`, `house-instrument`). A tile that is one Tremor part with its figure in Geist Mono, rolling when it changes. Use it when the person reads state before acting. A product whose work is the page (a calendar, a document, a conversation) with a grid of tiles on top is a dashboard with the words changed.
- **Lanes.** Not a component but a choice: work is shown where its shape lives (section 1, question 2). A board only when stages are the job.
- **The focus sheet** (`src/chrome/FocusSheet.tsx`, `together-focus-sheet`). An item opens by growing out of itself, as a morphing dialog on a desktop and a Vaul drawer on a phone. Use it for anything that opens into a detail. One tab stop per item, Enter opens, Escape closes.
- **Keys and figures** (`src/components/ui/texture-button.tsx`, `src/components/ui/sliding-number.tsx`). A primary control with travel, and every number in mono that rolls when it changes. These two are defaults, not options: the texture button once per screen, the figures wherever a number must line up.

## 4. What a reference is for

A reference gives the **feel and the parts**, never the arrangement. Look at it for how soft the corners are, how light the hairlines are, what a pill and a count chip look like, how a card is stacked inside. Take those. Do not take where things sit.

The arrangement of the Square UI board preview, described in words as the example of what not to build: a narrow rail of outline icons along the far left edge, a wider project sidebar beside it with a user card pinned at the bottom, a page title and a search field on a top bar, a row of tabs with count chips, and then a board of columns of soft cards. Rail, sidebar with user card, tab row, board: that arrangement is the reference's. The starter's first Operations board repeated it and the owner said so (`SKILL.md` rule 11). Its parts are fine; its arrangement is not ours.

Three arrangements fail on sight, whatever the data: **an alert banner over a big list with a right rail of cards** (the standard admin dashboard); **a sidebar with tabs and a board**; **the starter's own bench** (a grid of labelled specimens). When you look at a reference, write its region map in one line before you build; the comparison gate (`references/gates.md` section 9) uses it.

## 5. The comparison gate

Before the first render, write your region map next to the region map of every reference you looked at, and next to the bench and the optional house parts. Compare region by region, in order and in proportion. If yours matches any of them, change it until it matches none, then write "matches none of: ..." with the names. Do this again after any change that moves a region. A fresh reviewer given the reference pictures and your pictures compares them the same way; if they find a match, it is a failure whatever the script says.
