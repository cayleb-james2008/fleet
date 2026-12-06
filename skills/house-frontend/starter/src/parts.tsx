// Small shared parts of the screen. Each one is a thin skin of tokens over a library part.
import type { ReactNode } from "react";
import { ListChecks } from "lucide-react";
import { SlidingNumber } from "@/components/ui/sliding-number";
import { TextMorph } from "@/components/ui/text-morph";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { AvatarStack } from "@/components/kibo-ui/avatar-stack";
import { cn } from "@/lib/utils";

export type TagKey = "plan" | "ops" | "design" | "research" | "mint" | "dev" | "neutral" | "sky";
export type Tone = "rose" | "violet" | "sky" | "grey";
export type Person = { initials: string; name: string; tone: Tone };

// Full class strings, so Tailwind can see them.
const TAG: Record<TagKey, string> = {
  plan: "bg-tag-plan-bg text-tag-plan-fg",
  ops: "bg-tag-ops-bg text-tag-ops-fg",
  design: "bg-tag-design-bg text-tag-design-fg",
  research: "bg-tag-research-bg text-tag-research-fg",
  mint: "bg-tag-mint-bg text-tag-mint-fg",
  dev: "bg-tag-dev-bg text-tag-dev-fg",
  neutral: "bg-tag-neutral-bg text-tag-neutral-fg",
  sky: "bg-tag-sky-bg text-tag-sky-fg",
};

const TONE: Record<Tone, string> = {
  rose: "bg-av-rose-bg text-av-rose-fg",
  violet: "bg-av-violet-bg text-av-violet-fg",
  sky: "bg-av-sky-bg text-av-sky-fg",
  grey: "bg-av-grey-bg text-av-grey-fg",
};

/** Tint-on-tint tag pill: 22px high, 12px/500, no border. */
export function Tag({ k, children }: { k: TagKey; children: ReactNode }) {
  return (
    <Badge className={cn("h-[22px] rounded-full px-2.5 text-xs sm:h-[22px] sm:text-xs", TAG[k])}>{children}</Badge>
  );
}

/** Grey rounded-square count chip whose number rolls when it changes. */
export function Count({ n, className }: { n: number; className?: string }) {
  return (
    <Badge
      className={cn("h-5 min-w-5 rounded-chip bg-track px-1 font-mono text-xs text-ink-2 sm:h-5 sm:min-w-5 sm:text-xs", className)}
    >
      <SlidingNumber value={n} />
    </Badge>
  );
}

export function Dot({ className }: { className?: string }) {
  return <span aria-hidden className={cn("inline-block size-2 shrink-0 rounded-full", className)} />;
}

export function PersonAvatar({ p, size = 24 }: { p: Person; size?: number }) {
  return (
    <Avatar style={{ ["--avatar-size" as string]: `${size}px` }} title={p.name}>
      <AvatarFallback className={cn("text-xs font-medium", TONE[p.tone])}>{p.initials}</AvatarFallback>
    </Avatar>
  );
}

/** Avatar stack (Kibo UI) or the dashed "add" circle when nobody is on it yet. */
export function People({ people, size = 28 }: { people: Person[]; size?: number }) {
  if (!people.length)
    return (
      <span
        className="inline-flex size-6 items-center justify-center rounded-full border border-dashed border-disabled text-ink-3"
        title="No one yet"
      >
        <span className="text-xs leading-none">+</span>
      </span>
    );
  return (
    <AvatarStack size={size}>
      {people.map((p) => (
        <PersonAvatar key={p.name} p={p} size={size} />
      ))}
    </AvatarStack>
  );
}

export type PhaseTone = "inactive" | "info" | "warn" | "active";
const PHASE_TONE: Record<PhaseTone, string> = {
  inactive: "bg-pill-inactive-bg text-pill-inactive-fg",
  info: "bg-tag-ops-bg text-tag-ops-fg",
  warn: "bg-pill-warn-bg text-pill-warn-fg",
  active: "bg-pill-active-bg text-pill-active-fg",
};

/** Status label: the letters morph into the next label (Motion Primitives Text Morph). */
export function PhasePill({ phase, tone }: { phase: string; tone: PhaseTone }) {
  return (
    <Badge className={cn("h-[22px] rounded-full px-2.5 text-xs transition-colors sm:h-[22px] sm:text-xs", PHASE_TONE[tone])}>
      <TextMorph as="span">{phase}</TextMorph>
    </Badge>
  );
}

/** Subtask chip: checklist glyph and "2/4" where the 2 rolls. */
export function ProgressChip({ done, size }: { done: number; size: number }) {
  return (
    <span className="inline-flex h-7 w-fit items-center gap-1.5 rounded-chip border border-hairline px-2 font-mono text-xs font-medium text-ink-2">
      <ListChecks className="size-4 text-icon" strokeWidth={1.5} />
      <span className="inline-flex items-center">
        <SlidingNumber value={done} />
        <span>/{size}</span>
      </span>
    </span>
  );
}
