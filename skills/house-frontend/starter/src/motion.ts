// The one source of motion values for screen code. A screen never writes a stiffness, a damping, a bounce, a mass or a
// duration of its own; it takes one of these. Each value says where it
// comes from, so that a value can be traced to a library's own source and never to a guess.
//
// CSS has the same values as tokens in references/tokens.css (--dur-press, --dur-reveal, --dur-swap, --dur-enter,
// --dur-sheet and the one easing --ease-house); Tailwind takes them as duration-(--dur-press) and ease-(--ease-house).
// The two tables below are the same numbers in seconds and match the tokens in tokens.css.
//
// Cause first: a preset is for the thing it names, not for "making it feel alive".
// Anything used a hundred times a day, or triggered from the keyboard, takes `instant`.

/** Source: "one easing for CSS you write yourself". Equals --ease-house. */
export const ease = [0.23, 1, 0.32, 1] as [number, number, number, number];

/** Seconds. Source: Emil Kowalski Motion Contract v2.0: press 150ms, hover/reveal 180ms,
 *  swap 200ms, enter/drawer 220ms. Equal --dur-press, --dur-reveal, --dur-swap, --dur-enter and --dur-sheet. */
export const dur = { press: 0.15, reveal: 0.18, swap: 0.2, enter: 0.22, sheet: 0.22 };

/** Press feedback on a flat control, a tween. Source: "scale(0.97) 150ms on :active".
 *  For a Motion element's whileTap; CSS controls use duration-(--dur-press). */
export const press = { duration: dur.press, ease };

/** A pill or a highlight gliding to the chosen item (Motion Primitives Animated Background, a layoutId glide).
 *  Source: Emil Kowalski spring indicator: stiffness 450, damping 35, mass 0.7 (interruptible physics). */
export const glide = { type: "spring" as const, stiffness: 450, damping: 35, mass: 0.7 };

/** A card growing into its detail, a dialog opening (Motion Primitives Morphing Dialog).
 *  Source: Motion Primitives: the dialog's own demo, bounce 0.05; the starter keeps 0.3. */
export const open = { type: "spring" as const, bounce: 0.05, duration: 0.3 };

/** A number or a word changing while the person watches (Motion Primitives Sliding Number, Text Morph).
 *  Source: Motion Primitives: stiffness 280, damping 18, mass 0.3, one spring per digit. */
export const roll = { type: "spring" as const, stiffness: 280, damping: 18, mass: 0.3 };

/** The island changing size or content (Cult UI Dynamic Island).
 *  Source: Cult UI: Dynamic Island stiffness 400, damping 30. */
export const island = { type: "spring" as const, stiffness: 400, damping: 30 };

/** An item moving to where it now belongs, a list reordering (a Motion `layout` prop, a layoutId move).
 *  Source: Motion: the per-property default for scale on a motion component,
 *  stiffness 550, damping 30, which carries velocity if the move is interrupted. (Motion's own default for a layout
 *  change with no transition is a 0.45 s tween; pass this when the person can interrupt it.) */
export const layout = { type: "spring" as const, stiffness: 550, damping: 30 };

/** Something fading or sliding in a short distance: a status line, a menu, a tooltip.
 *  Source: Tremor Raw hover card and tooltip, 150 ms, and section 4, "menus 150 to 250 ms". */
export const reveal = { duration: dur.reveal, ease };

/** Seconds between the children of a group entering one after the other (a delay for `staggerChildren`).
 *  Source: Motion Primitives Animated Group, 0.1 s per child. Never on a list he refilters. */
export const stagger = 0.1;

/** No motion: a change from the keyboard or one made a hundred times a day. */
export const instant = { duration: 0 };
