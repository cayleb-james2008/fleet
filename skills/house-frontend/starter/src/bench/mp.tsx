// Motion Primitives: restrained, tactile micro-interactions and shared layout transitions.
import { useState } from "react";
import { Minus, Plus, Circle, Square, Triangle, Hexagon } from "lucide-react";
import { AnimatedBackground } from "@/components/ui/animated-background";
import { SlidingNumber } from "@/components/ui/sliding-number";
import { TextMorph } from "@/components/ui/text-morph";
import { Dock, DockIcon, DockItem, DockLabel } from "@/components/ui/dock";
import {
  MorphingDialog, MorphingDialogClose, MorphingDialogContainer, MorphingDialogContent,
  MorphingDialogDescription, MorphingDialogSubtitle, MorphingDialogTitle, MorphingDialogTrigger,
} from "@/components/ui/morphing-dialog";
import { Button } from "@/components/ui/button";
import { INSTALL } from "./install";
import { Readout, type Specimen } from "./kit";

function GlideStage() {
  const [v, setV] = useState("one");
  const items = [["one", "One"], ["two", "Two"], ["three", "Three"]];
  return (
    <div className="flex flex-col items-center gap-3">
      <div role="group" aria-label="Choice" className="inline-flex gap-0.5 rounded-xl bg-track p-0.5">
        <AnimatedBackground defaultValue="one" onValueChange={(id) => id && setV(id)} className="rounded-[10px] bg-surface shadow-raised" transition={{ type: "spring", bounce: 0.1, duration: 0.35 }}>
          {items.map(([id, label]) => (
            <button key={id} type="button" data-id={id} data-specimen-action aria-pressed={v === id}
              className="h-10 min-w-[76px] cursor-pointer rounded-[10px] px-3 text-sm font-medium text-ink-2 outline-none transition-colors focus-visible:ring-2 focus-visible:ring-blue data-[checked=true]:text-ink motion-safe:active:scale-[0.97]">
              {label}
            </button>
          ))}
        </AnimatedBackground>
      </div>
      <Readout id="value">selected: {v}</Readout>
    </div>
  );
}

function RollStage() {
  const [n, setN] = useState(42);
  return (
    <div className="flex items-center gap-4">
      <Button variant="outline" size="icon-lg" aria-label="Decrease" data-specimen-action onClick={() => setN((x) => x - 1)}><Minus className="size-4" strokeWidth={1.5} /></Button>
      <div className="font-mono text-[40px] font-medium leading-[44px] tracking-tight"><SlidingNumber value={n} /></div>
      <Button variant="outline" size="icon-lg" aria-label="Increase" data-specimen-action onClick={() => setN((x) => x + 1)}><Plus className="size-4" strokeWidth={1.5} /></Button>
    </div>
  );
}

const WORDS = ["Idle", "Working", "Checking", "Ready"];
function MorphStage() {
  const [i, setI] = useState(0);
  return (
    <div className="flex flex-col items-center gap-4">
      <TextMorph as="span" className="text-title font-medium">{WORDS[i]}</TextMorph>
      <Button variant="outline" data-specimen-action onClick={() => setI((x) => (x + 1) % WORDS.length)}>Next word</Button>
    </div>
  );
}

function DialogStage() {
  return (
    <MorphingDialog transition={{ type: "spring", bounce: 0.05, duration: 0.3 }}>
      <MorphingDialogTrigger thing="mp-morphing-dialog" className="flex w-56 flex-col items-start gap-1 border border-hairline bg-surface p-4 text-left shadow-card" style={{ borderRadius: 14 }}>
        <span className="text-ui font-medium">Card</span>
        <span className="text-sm text-ink-2">Press to grow it open</span>
      </MorphingDialogTrigger>
      <MorphingDialogContainer>
        <MorphingDialogContent style={{ borderRadius: 20 }} className="relative w-[min(420px,calc(100vw-32px))] border border-hairline bg-surface p-5 text-ink shadow-lift">
          <MorphingDialogClose className="absolute right-3 top-3 grid size-9 place-items-center rounded-lg text-icon hover:bg-board focus-visible:outline-2 focus-visible:outline-blue">
            <Minus className="size-4" strokeWidth={1.5} />
          </MorphingDialogClose>
          <MorphingDialogTitle className="pr-10 text-ui font-medium">Card</MorphingDialogTitle>
          <MorphingDialogSubtitle className="text-sm text-ink-2">Grown out of the card that was pressed</MorphingDialogSubtitle>
          <MorphingDialogDescription className="mt-3 text-sm text-ink-2">Escape or the close key sends it back to where it grew from.</MorphingDialogDescription>
        </MorphingDialogContent>
      </MorphingDialogContainer>
    </MorphingDialog>
  );
}

function DockStage() {
  const keys = [{ id: "a", Icon: Circle }, { id: "b", Icon: Square }, { id: "c", Icon: Triangle }, { id: "d", Icon: Hexagon }];
  const [on, setOn] = useState("a");
  return (
    <div className="flex flex-col items-center gap-3">
      <Dock magnification={64} distance={120} className="rounded-2xl border border-hairline bg-surface px-2 pb-2 pt-2 shadow-raised">
        {keys.map(({ id, Icon }) => (
          <DockItem key={id} data-specimen-action data-dock-key={id} aria-label={`Key ${id.toUpperCase()}`} aria-current={on === id ? "true" : undefined} onClick={() => setOn(id)}
            className="h-11 min-w-11 cursor-pointer rounded-xl bg-track text-ink-2 outline-none transition-colors hover:text-ink focus-visible:ring-2 focus-visible:ring-blue aria-[current=true]:text-blue">
            <DockLabel>{`Key ${id.toUpperCase()}`}</DockLabel>
            <DockIcon><Icon className="size-5" strokeWidth={1.5} aria-hidden /></DockIcon>
          </DockItem>
        ))}
      </Dock>
      <Readout id="value">current: {on.toUpperCase()}</Readout>
    </div>
  );
}

export const MP: Specimen[] = [
  { id: "mp-animated-background", name: "Animated Background", group: "motion-primitives", libs: "Motion Primitives", file: "src/components/ui/animated-background.tsx", install: INSTALL.mp,
    when: "Reach for it when one selection among a few must show where it landed, with a pill that glides from item to item.", Stage: GlideStage },
  { id: "mp-sliding-number", name: "Sliding Number", group: "motion-primitives", libs: "Motion Primitives", file: "src/components/ui/sliding-number.tsx", install: INSTALL.mp,
    when: "Reach for it for any figure that changes while the person watches, so each digit rolls and the value is read once by a screen reader.", Stage: RollStage },
  { id: "mp-text-morph", name: "Text Morph", group: "motion-primitives", libs: "Motion Primitives", file: "src/components/ui/text-morph.tsx", install: INSTALL.mp,
    when: "Reach for it for a short label that changes meaning, where the letters that stay should stay put.", Stage: MorphStage },
  { id: "mp-morphing-dialog", name: "Morphing Dialog", group: "motion-primitives", libs: "Motion Primitives", file: "src/components/ui/morphing-dialog.tsx", install: INSTALL.mp,
    when: "Reach for it when opening a thing should show that the sheet is the same object, grown out of the card that was pressed.", Stage: DialogStage },
  { id: "mp-dock", name: "Dock", group: "motion-primitives", libs: "Motion Primitives", file: "src/components/ui/dock.tsx", install: INSTALL.mpDock,
    when: "Reach for it for a short row of keys whose size answers the pointer, as the bare library part; the house Dock under House pieces is built on it.", Stage: DockStage },
];
