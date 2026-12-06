# Need to component

Two agents given the same need must reach for the same part. Find the need in the left column, use the part and file named, follow the rule. The last column is the specimen on the bench (`starter/src/bench/`), where the part is shown at work: open it before you use the part. Files are under `starter/src/` (copy them from there; do not rewrite them). "Skin" means a thin wrapper in `parts.tsx` that puts the tokens over a library part.

This table says which **part** serves a need. It says nothing about where parts sit; that comes from the product's job (`references/composing.md`). If a need is not in the table, take the closest row and write the gap in your `ROLE-COVERAGE.md` (`SKILL.md` step 2). Then add a row here once the part is chosen. Do not invent a part when a row exists.

## Role coverage: the need that calls for each library

`ROLE-COVERAGE.md` (`SKILL.md` step 2) has one row per library: `Library | Need of this product | Part used and its file | If "no need here": why`. The need is this product's, in words; "no need here" is rare (three at most). Which need calls for which library, and the part:

| Library | A product has a need for it when | Part | Specimen |
|---|---|---|---|
| Motion Primitives | something opens into its detail; a number or label changes while watched; a highlight travels between views; a region is scrolled to; a view is chosen; work is running; a long page is read | Morphing Dialog; Sliding Number, Text Morph; Animated Background; In View, Animated Group, Spotlight, Border Trail, Text Shimmer, Transition Panel, Scroll Progress, Magnetic | `mp-morphing-dialog`, `mp-sliding-number`, `mp-text-morph`, `mp-animated-background`, `mp-in-view`, `mp-animated-group`, `mp-spotlight`, `mp-border-trail`, `mp-text-shimmer`, `mp-transition-panel`, `mp-scroll-progress`, `mp-magnetic` |
| COSS UI | the person types, presses, filters or reads dense rows (always, in some part) | Input Group, Button, Tabs, Table, Badge, Tooltip | `coss-*` |
| Cult UI | an item should grow open with spring physics, or one live sentence leads | Expandable, Dynamic Island (not the Texture Button alone) | `cult-expandable`, `cult-dynamic-island` |
| Kibo UI | it has states (pills), stages (kanban), a sequence or plan (gantt) or dates (calendar) | Pill, Kanban, Gantt, Calendar | `kibo-*` |
| Tremor | it has figures: a trend, a share, a ranked handful | Spark chart, Progress Circle, Bar List, Category Bar, Tracker | `tremor-*` |
| Vaul | a detail or a choice opens on a phone | Drawer (alone, or inside the Focus Sheet) | `vaul-drawer`, `together-focus-sheet` |
| Sonner | the person acts and the result is not where they look | toast, one Toaster; the text says what happened | `sonner-toast` |
| Motion | the product has an object that moves, reorders or glides | `layoutId` glide, `layout` reorder, a spring on the object | `motion-layoutid`, `motion-flip`, `motion-spring` |

The script reads the part names above from `scripts/role-coverage.mjs`; a new part is added there in the same change.

## Parts by need

| Need | Part | Library | File | When and how | Bench specimen |
|---|---|---|---|---|---|
| Search with a keyboard hint | `InputGroup` + `InputGroupAddon` + `Kbd` | COSS UI | `components/ui/input-group.tsx`, `kbd.tsx` | A screen that lists items (a board, a table, any list) gets one search field with a command-K chip, whether or not the brief names it; nothing else is added unasked (`SKILL.md` step 5). It filters that list, matching the visible text fields, and when nothing matches the empty state says what was searched. Command-K (or ctrl-K) focuses it. Placeholder says what is searched ("Search words") | `coss-input-group` |
| Tabs with counts | `Tabs` (underline variant) + `Badge` or `Count` | COSS UI + skin | `components/ui/tabs.tsx`, `parts.tsx` | Filters of one list that the person flips between. The active tab is an underline on the hairline, never a filled pill. A count chip after the label when the number is meaningful | `coss-tabs` |
| Segmented switch | `AnimatedBackground` around icon+label buttons, in a grey track | Motion Primitives | `components/ui/animated-background.tsx` | A switch between two to four views of the same data. Track `bg-track`, active segment a raised white pill that glides. COSS `segmented-control.tsx` is the CSS-only alternative (its indicator moves in 200 ms); pick one per product | `mp-animated-background`, `coss-segmented-control` |
| Primary action | `TextureButton variant="primary"` | Cult UI | `components/ui/texture-button.tsx` | One per screen: the thing the screen is for. Add the press `active:translate-y-px active:scale-[0.97]`. It is the one gradient on the screen (`references/reconcile.md` item 9) | `cult-texture-button` |
| Other buttons | `Button`: `default` (blue), `outline`, `secondary`, `ghost`, `destructive`, `destructive-outline`, `link`; sizes `xs sm default lg xl icon` | COSS UI | `components/ui/button.tsx` | `default` blue: confirm inside a dialog or form. `outline`: normal actions and the full-width add bar of a column. `ghost`: low emphasis and icon buttons. `destructive`: only the final confirm of a delete. Icon-only buttons need `aria-label` | `coss-button` |
| Tag pill | `Tag` | COSS Badge + skin | `parts.tsx` | A category word on a card or row. 22 px high, 12 px, 500 weight, tint on tint, no border. At most two per card. One hue per category, kept the same across the whole app | `house-parts` |
| Status label | `PhasePill` | COSS Badge + Motion Primitives Text Morph | `parts.tsx` | A state that changes over time. Pill colours from the `pill-*` tokens. When the state changes the letters morph | `house-parts`, `mp-text-morph` |
| Status dot | `Dot` | token colours | `parts.tsx` | 8 px circle before a name. Green done, blue active, amber waiting, clay fixing, red-orange or red failed. Never the only signal: the label stays beside it | `house-parts` |
| Group of small facts or filters | `Pill`, `PillAvatar`, `PillDelta`, `PillStatus`, `PillButton` | Kibo UI | `components/kibo-ui/pill/index.tsx` | A row of pills, each carrying a face, a status dot, a change arrow or a remove key. Do not use `pulse` (an endless animation) on a pill that is not a live status | `kibo-pill` |
| Pipeline stages | `Tracker` blocks over the stage names, plus `Dot` | Tremor + tokens | `components/Tracker/Tracker.tsx`, `parts.tsx` | A fixed sequence of stages or many small outcomes in a row. Colour by state. The blocks answer the pointer only, so write what the row adds up to beside it | `tremor-tracker` |
| Count chip | `Count` | COSS Badge + Motion Primitives Sliding Number | `parts.tsx` | Number of items in a tab, column or list. Grey rounded square, Geist Mono. The number rolls when it changes | `house-parts` |
| Avatar, avatar stack | `PersonAvatar`, `People`, `AvatarStack` | COSS Avatar + Kibo Avatar Stack | `parts.tsx`, `components/ui/avatar.tsx`, `components/kibo-ui/avatar-stack/index.tsx` | Who is on it. Initials on a pastel tint (`av-*` tokens), stacked with ring and overlap. When nobody is on it, the dashed circle with a plus. For a model or service, its short name in mono | `kibo-avatar-stack`, `coss-badge-avatar`, `house-parts` |
| Subtask or step progress chip | `ProgressChip` | skin + Sliding Number | `parts.tsx` | "2/4" with a checklist glyph, where the 2 rolls. For countable steps | `house-parts` |
| Progress ring | `ProgressCircle` | Tremor | `components/ProgressCircle/ProgressCircle.tsx` | One percentage that matters. Not for decoration | `tremor-progress-circle` |
| Trend line | `SparkAreaChart` with `fill="none"`, `SparkLineChart`, `SparkBarChart` | Tremor | `components/SparkChart/SparkChart.tsx` | A small trend. No gradient fill. One visual per tile | `tremor-spark` |
| Ranked handful of quantities | `BarList` | Tremor | `components/BarList/BarList.tsx` | Named quantities on one shared scale; with `onValueChange` each bar is a key | `tremor-bar-list` |
| One total split into parts | `CategoryBar` | Tremor | `components/CategoryBar/CategoryBar.tsx` | A total in parts, with an optional marker | `tremor-category-bar` |
| Bigger charts | Tremor Raw area, bar, line, donut | Tremor, not yet in the starter | fetch from the commit pinned in `stack.md` | Only when the chart is the point of the screen. Token colours via `chartColors.ts`; animation stays off | none yet |
| Instrument tile and figure | `Tile`, `Figure`, `Chip`, `Unit` | house piece on Tremor + Sliding Number | `chrome/Instrument.tsx` | A label, one big number in Geist Mono that rolls, an optional chip and one visual. Only when the person reads state before acting (`references/composing.md` section 3) | `house-instrument` |
| Board of stages | `KanbanProvider`, `KanbanBoard`, `KanbanHeader`, `KanbanCards`, `KanbanCard` | Kibo UI (dnd-kit) | `components/kibo-ui/kanban/index.tsx` | Work that moves through stages, when stages are the job. One tab stop per card: Enter opens or picks it, D lifts it, the arrow keys move it, D drops it, Escape cancels; the card text says so (`aria-describedby`). Nothing interactive inside another interactive element | `kibo-kanban`, `together-coss-in-kibo` |
| Time lane | `GanttProvider`, `GanttTimeline`, `GanttFeatureRow` and friends | Kibo UI | `components/kibo-ui/gantt/index.tsx` | Work that occupies stretches of time. Finest unit is a day (50 px a day); scroll it to today on mount | `kibo-gantt` |
| Calendar | `CalendarProvider`, `CalendarHeader`, `CalendarBody`, `CalendarDatePagination` | Kibo UI | `components/kibo-ui/calendar/index.tsx` | Dated things where the month is the map. Cells use a minimum height; put it in a box that scrolls sideways on a phone | `kibo-calendar` |
| Table | `Table`, `TableHeader`, `TableRow`, `TableCell` | COSS UI | `components/ui/table.tsx` | Dense rows, or any list with many columns. Tinted header band with 12 px uppercase labels, row hairlines, no full grid. Ids and times in mono. Every row has one tab stop | `coss-table` |
| Dialog that grows from its trigger | `MorphingDialog` and parts | Motion Primitives | `components/ui/morphing-dialog.tsx` | Opening the detail of a card or row: the card itself becomes the dialog. Pointer devices at 640 px and wider. Pass the transition from `motion.md` | `mp-morphing-dialog` |
| Detail that opens on any device | `FocusSheet` | house piece on Motion Primitives + Vaul | `chrome/FocusSheet.tsx` | The morphing dialog from 640 px, a Vaul drawer with snap points below, one body written once | `together-focus-sheet` |
| Drawer | `Drawer` (Vaul) | Vaul | the package (`vaul`) | A sheet from the bottom of a phone that follows the finger and rests on snap points | `vaul-drawer` |
| Toast | `toast.success`, `toast.error`; one `Toaster` | Sonner | the package (`sonner`), `App.tsx` | The result of an action that is not visible where the person is looking. Not for errors the person must act on: those stay inline | `sonner-toast` |
| Counts that roll | `SlidingNumber` | Motion Primitives | `components/ui/sliding-number.tsx` | Any number that changes while the person watches. Never on first paint: only between two real values | `mp-sliding-number` |
| Labels that morph | `TextMorph` | Motion Primitives | `components/ui/text-morph.tsx` | A short label that changes meaning. Not for sentences | `mp-text-morph` |
| Region that arrives when scrolled to | `InView` | Motion Primitives | `components/ui/in-view.tsx` | Cause: he scrolled to it. A block below the fold that should arrive once (it stays after). Not for a table or a list he refilters, and not for anything above the fold on load. Pass `viewOptions={{ root }}` inside a scroll region | `mp-in-view` |
| Pieces that arrive in order | `AnimatedGroup` | Motion Primitives | `components/ui/animated-group.tsx` | Cause: he opened it. The pieces of a detail, a menu or a sheet that was just opened, mounted by the press so they arrive on every opening (`fade` or `slide`, 0.1 s apart). Not for a list on first paint | `mp-animated-group` |
| Soft light over a card that opens | `Spotlight` | Motion Primitives | `components/ui/spotlight.tsx` | Cause: hover. Inside a card or row that responds to a press, under the content (the press target sits above it, `relative`). Shows what will respond; not for anything inert | `mp-spotlight` |
| Line along the edge of a live thing | `BorderTrail` | Motion Primitives | `components/ui/border-trail.tsx` | Cause: live work. Mounted only while the thing runs, removed when it stops; the parent is `relative` and rounded. Still (the whole edge) under reduced motion. Never on an idle card | `mp-border-trail` |
| Label of work in progress | `TextShimmer` | Motion Primitives | `components/ui/text-shimmer.tsx` | Cause: live work. A one-word label ("Working") that becomes plain text when the work ends. Not for a title or body text | `mp-text-shimmer` |
| Content that changes with the chosen view | `TransitionPanel` | Motion Primitives | `components/ui/transition-panel.tsx` | Cause: he chose a view by click. Pair it with a Segmented Control or Tabs that holds the choice; keyboard-driven switching should stay instant (`references/motion.md` section 2) | `mp-transition-panel` |
| Reading position | `ScrollProgress` | Motion Primitives | `components/ui/scroll-progress.tsx` | Cause: scrolling. A long page: `fixed inset-x-0 top-0 h-0.5 bg-blue`; a long scroll region: `sticky top-0` inside it with `containerRef`. Not for a page that fits one screen | `mp-scroll-progress` |
| The one primary action leaning to the pointer | `Magnetic` | Motion Primitives | `components/ui/magnetic.tsx` | Cause: the pointer is near. Optional, once per screen at most, on the one primary action only; `actionArea="parent"` with a padded parent gives the near zone. Does nothing on touch or under reduced motion | `mp-magnetic` |
| A tile whose detail stays folded | `Expandable`, `ExpandableTrigger`, `ExpandableContent` | Cult UI | `components/ui/expandable.tsx` | A tile that pushes its neighbours when opened. The height spring is a recorded exception to the motion floor | `cult-expandable` |
| One live sentence | `DynamicIsland` | Cult UI | `components/ui/dynamic-island.tsx`, `chrome/Island.tsx` | Only when the product has one live sentence (`references/composing.md` section 3) | `cult-dynamic-island`, `house-island` |
| Highlight that travels | `motion.span layoutId` | Motion | the package (`motion`) | Hover or focus highlight gliding between items; also under Animated Background | `motion-layoutid` |
| Items that change place | `motion.li layout` | Motion | the package (`motion`) | A list that reorders: each item slides from where it was to where it is | `motion-flip` |
| Something the person can redirect mid-motion | a physics spring (stiffness, damping) | Motion | the package (`motion`) | A spring carries velocity if interrupted; duration-based springs do not | `motion-spring` |
| Floating row of keys | `HouseDock` | house piece on Motion Primitives dock | `chrome/Dock.tsx`, `components/ui/dock.tsx` | Only when there are four to six real places to go (`references/composing.md` section 3) | `house-dock`, `mp-dock` |
| Tooltip | `Tooltip` family | COSS UI | `components/ui/tooltip.tsx` | Names an icon-only button. One `TooltipProvider` at the root. Tremor parts that need a note use `components/Tooltip/Tooltip.tsx` | `coss-tooltip`, `tremor-tooltip` |
| Popover, plain dialog, context menu, command list | `Popover`, `Dialog`, `ContextMenu`, `Command` | shadcn default registry, pulled in by Kibo | `components/ui/popover.tsx`, `dialog.tsx`, `context-menu.tsx`, `command.tsx` | Use the plain dialog for a confirm or a short form when nothing grew into it; the others as their names say | `dep-popover`, `dep-dialog`, `dep-context-menu`, `dep-command` |
| Card surface, scrolling region | `Card`, `ScrollArea` | shadcn default registry | `components/ui/card.tsx`, `scroll-area.tsx` | A plain white surface; a panel that scrolls on its own (give it a focusable child if it holds controls) | `dep-card`, `dep-scroll-area` |
| Theme toggle | `useTheme` + icon button | local | `chrome/theme.tsx`, `index.html` (sets `data-theme` before first paint) | Light is the default; dark follows the system until he chooses. Stored in localStorage, wrapped in try/catch | the key at the top of the bench |
| Icons | lucide-react, `strokeWidth={1.5}`, `text-icon` | lucide | everywhere | One set, one weight. Grey, blue when active. No emoji | everywhere |

A card, whatever holds it, is never text-only: tags, avatars, a progress chip or a footer (`SKILL.md` rule 4). Its anatomy, top to bottom: tags, title (15 px, 500), a line of secondary text, progress chip, a full-width hairline, footer with faces on the left and a time in mono on the right.

## Gaps: not in the starter yet

These needs exist but the starter has no part for them. Pick the part below, add it with the command in `stack.md`, then add a row to the table above in the same change.

| Need | Reach for | Note |
|---|---|---|
| Dropdown menu, select, switch, toggle group | COSS UI `menu`, `select`, `switch`, `toggle-group` | Listed in the COSS study; not installed or read at source here. Menu radius 28 outer, 14 for rows, groups split by dividers (`references/square-ui-spec.md` section 4) |
| Empty state | tokens only | The kit showed none. Write one line saying what is missing and one button to fix it, on `bg-board`. Do not draw an illustration |
| Loading state | COSS `spinner` for a button; skeleton blocks on `bg-track` | Skeleton sweep only after 200 ms of waiting, so fast loads show nothing |
| Error state | `Badge variant="error"` or inline text in `text-destructive-foreground` + a retry button | Errors stay on screen until dealt with; do not use a toast |
| Notifications as cards | Sonner custom toast | Cult UI Halo Toast wraps Sonner; its gradients clash with the rules |

## Which part wins when two libraries offer one

| Need | Use | Not |
|---|---|---|
| Badge or pill | COSS `badge.tsx` (with the `Tag`, `Count`, `PhasePill` skins); Kibo `pill` for a group of facts | Kibo `status`, `announcement`; Cult `halo-badge` |
| Tabs | COSS `tabs.tsx` | Cult `direction-aware-tabs`, `halo-tabs` |
| Sliding selection | Motion Primitives `animated-background` | COSS `segmented-control` used on its own where a glide is wanted |
| Kanban | Kibo `kanban` | Cult `kanban-board` (needs `next/image`) |
| Button, secondary kinds | COSS `button` | Cult `texture-button` `secondary`, `minimal`, `accent`, `icon` variants (more gradients) |
| Dialog from a trigger | Motion Primitives `morphing-dialog` | Cult `morph-surface` |
| Toast | Sonner | COSS `toast`, Cult `halo-toast` |
| Rolling number | Motion Primitives `sliding-number` | Cult `rolling-number`, Motion Primitives `animated-number` (these are the spring variants; pick one and keep it) |
| Charts | Tremor Raw | Recharts used raw |
