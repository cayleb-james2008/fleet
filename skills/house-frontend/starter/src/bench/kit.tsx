// What every specimen is: the part itself, the smallest neutral content that makes it move, and a label strip.
// There is no company, no person and no business story anywhere on the bench.
import type { ReactElement, ReactNode } from "react";

export type GroupKey = "motion-primitives" | "coss" | "cult" | "kibo" | "tremor" | "vaul-sonner" | "motion" | "house" | "together" | "deps";

export type Specimen = {
  id: string;
  name: string;
  group: GroupKey;
  /** The library or libraries, as named on the label. */
  libs: string;
  /** The file the part lives in, under skill/starter/. */
  file: string;
  /** Install lines from STACK.lock.md. */
  install: readonly string[];
  /** One sentence: when to reach for it. */
  when: string;
  Stage: () => ReactElement;
  /** Spans the full width of the bench (wide widgets). */
  wide?: boolean;
  /** Set when the part has nothing to press: the reason, and the card is marked data-specimen-still. */
  still?: string;
};

/** The line under a stage that says what the specimen just did. Polite live region, Geist Mono. */
export function Readout({ children, id }: { children: ReactNode; id?: string }) {
  return <p data-readout={id ?? ""} aria-live="polite" className="font-mono text-xs text-ink-2">{children}</p>;
}
