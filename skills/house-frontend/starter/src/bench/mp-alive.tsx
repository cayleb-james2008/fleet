// Motion Primitives, the parts that make an interface feel alive in a functional way: each one has a cause (what the
// person did, or what is running) and nothing here moves without one. Same group as mp.tsx on the bench.
import { useRef, useState } from "react";
import { InView } from "@/components/ui/in-view";
import { AnimatedGroup } from "@/components/ui/animated-group";
import { Spotlight } from "@/components/ui/spotlight";
import { BorderTrail } from "@/components/ui/border-trail";
import { TextShimmer } from "@/components/ui/text-shimmer";
import { TransitionPanel } from "@/components/ui/transition-panel";
import { ScrollProgress } from "@/components/ui/scroll-progress";
import { Magnetic } from "@/components/ui/magnetic";
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control";
import { Button } from "@/components/ui/button";
import { INSTALL } from "./install";
import { Readout, type Specimen } from "./kit";

const times = (n: number) => `${n} ${n === 1 ? "time" : "times"}`;
const where = (el: HTMLElement) => {
  const max = el.scrollHeight - el.clientHeight;
  return max <= 0 || el.scrollTop <= 1 ? "top" : el.scrollTop >= max - 1 ? "end" : "middle";
};

// Cause: he scrolled to it. The region is below the fold of its box, arrives once, and stays.
function InViewStage() {
  const box = useRef<HTMLDivElement>(null);
  const [at, setAt] = useState("top");
  const goToIt = () => box.current?.scrollTo({ top: box.current.scrollHeight, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  return (
    <div className="flex w-full max-w-sm flex-col items-center gap-3">
      <div ref={box} tabIndex={0} role="region" aria-label="Scrolling box" data-specimen-action onScroll={(e) => setAt(where(e.currentTarget))}
        className="h-40 w-full overflow-y-auto rounded-xl border border-hairline bg-surface p-3 outline-none focus-visible:ring-2 focus-visible:ring-blue">
        <p className="text-sm text-ink-2">Scroll down. The block below arrives once, then stays.</p>
        <div className="h-48" aria-hidden />
        <InView viewOptions={{ root: box, amount: 0.6 }}>
          <div data-arrives className="rounded-lg bg-board p-3 text-sm font-medium">Arrived</div>
        </InView>
        <div className="h-4" aria-hidden />
      </div>
      <Button variant="outline" onClick={goToIt}>Scroll to it</Button>
      <Readout id="value">box: {at}</Readout>
    </div>
  );
}

// Cause: he opened it. The pieces are mounted by the press, so they arrive in order each time it opens.
const PIECES = ["Piece one", "Piece two", "Piece three", "Piece four"];
function GroupStage() {
  const [open, setOpen] = useState(false);
  const [n, setN] = useState(0);
  return (
    <div className="flex w-full max-w-xs flex-col items-center gap-3">
      <Button variant="outline" data-specimen-action aria-expanded={open} aria-controls="mp-group-pieces" onClick={() => { if (!open) setN((x) => x + 1); setOpen(!open); }}>{open ? "Close" : "Open"}</Button>
      <div id="mp-group-pieces" className="h-[176px] w-full">
        {open && (
          <AnimatedGroup preset="slide" className="flex flex-col gap-2">
            {PIECES.map((p) => <div key={p} data-piece className="rounded-lg border border-hairline bg-surface px-3 py-2 text-sm">{p}</div>)}
          </AnimatedGroup>
        )}
      </div>
      <Readout id="value">opened {times(n)}</Readout>
    </div>
  );
}

// Cause: hover. The light shows that this thing responds and opens. The button fills the card above the light.
function SpotStage() {
  const [n, setN] = useState(0);
  return (
    <div className="flex flex-col items-center gap-3">
      <div className="relative w-64 rounded-[14px] border border-hairline bg-surface shadow-card">
        <Spotlight size={180} />
        <button type="button" data-specimen-action onClick={() => setN((x) => x + 1)}
          className="relative flex w-full cursor-pointer flex-col items-start gap-1 rounded-[14px] p-4 text-left outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-blue">
          <span className="text-ui font-medium">Card</span>
          <span className="text-sm text-ink-2">Press to open it</span>
        </button>
      </div>
      <Readout id="value">opened {times(n)}</Readout>
    </div>
  );
}

// Cause: live work. The trail exists only while the thing is running; stopping it removes the trail.
function TrailStage() {
  const [running, setRunning] = useState(true);
  return (
    <div className="flex flex-col items-center gap-3">
      <div className="relative w-64 rounded-[14px] border border-hairline bg-surface p-4">
        {running && <BorderTrail size={72} />}
        <p className="text-ui font-medium">Run</p>
        <p className="text-sm text-ink-2">{running ? "Running now" : "Stopped"}</p>
      </div>
      <Button variant="outline" data-specimen-action onClick={() => setRunning((r) => !r)}>{running ? "Stop" : "Start"}</Button>
      <Readout id="value">state: {running ? "running" : "stopped"}</Readout>
    </div>
  );
}

// Cause: live work. Only the label of something in progress shimmers; when it finishes the label is plain.
function ShimmerStage() {
  const [working, setWorking] = useState(true);
  return (
    <div className="flex flex-col items-center gap-3">
      <p className="text-title font-medium" data-shimmer-label>
        {working ? <TextShimmer as="span">Working</TextShimmer> : <span className="text-ink-2">Done</span>}
      </p>
      <Button variant="outline" data-specimen-action onClick={() => setWorking((w) => !w)}>{working ? "Finish" : "Start again"}</Button>
      <Readout id="value">state: {working ? "working" : "done"}</Readout>
    </div>
  );
}

// Cause: he chose another view. Three views, one panel; the old one leaves, the new one arrives.
const VIEWS = ["one", "two", "three"];
function PanelStage() {
  const [i, setI] = useState(0);
  return (
    <div className="flex w-full max-w-xs flex-col items-center gap-3">
      <SegmentedControl aria-label="View">
        {VIEWS.map((id, k) => (
          <SegmentedControlItem key={id} data-specimen-action data-id={id} aria-pressed={i === k} data-checked={i === k ? "" : undefined} onClick={() => setI(k)}>{id[0].toUpperCase() + id.slice(1)}</SegmentedControlItem>
        ))}
      </SegmentedControl>
      <TransitionPanel activeIndex={i} className="h-14 w-full">
        {VIEWS.map((id) => <div key={id} data-panel className="rounded-lg border border-hairline bg-surface p-3 text-sm">Panel {id}</div>)}
      </TransitionPanel>
      <Readout id="value">view: {VIEWS[i]}</Readout>
    </div>
  );
}

// Cause: scrolling. The bar is the reading position of the box; on a page it is the fixed bar at the top.
function ScrollStage() {
  const box = useRef<HTMLDivElement>(null);
  const [pct, setPct] = useState(0);
  return (
    <div className="flex w-full max-w-sm flex-col items-center gap-3">
      <div ref={box} tabIndex={0} role="region" aria-label="Long text" data-specimen-action data-scroller
        onScroll={(e) => { const el = e.currentTarget; setPct(Math.round((el.scrollTop / Math.max(1, el.scrollHeight - el.clientHeight)) * 100)); }}
        className="h-40 w-full overflow-y-auto rounded-xl border border-hairline bg-surface outline-none focus-visible:ring-2 focus-visible:ring-blue">
        <ScrollProgress containerRef={box} className="sticky top-0 z-10 w-full bg-blue" />
        <div className="flex flex-col gap-2 p-3">
          {Array.from({ length: 24 }, (_, k) => <p key={k} className="text-sm text-ink-2">Line {k + 1} of the text</p>)}
        </div>
      </div>
      <Readout id="value">read: {pct}%</Readout>
    </div>
  );
}

// Cause: the pointer is near it. The one primary action leans toward it; once per screen at most.
function MagnetStage() {
  const [n, setN] = useState(0);
  return (
    <div className="flex flex-col items-center gap-3">
      <div data-near-zone className="p-8">
        <Magnetic actionArea="parent" range={140}>
          <Button data-specimen-action onClick={() => setN((x) => x + 1)}>Primary action</Button>
        </Magnetic>
      </div>
      <Readout id="value">pressed {times(n)}</Readout>
    </div>
  );
}

export const MP_ALIVE: Specimen[] = [
  { id: "mp-in-view", name: "In View", group: "motion-primitives", libs: "Motion Primitives", file: "src/components/ui/in-view.tsx", install: INSTALL.mpInView,
    when: "Reach for it for a region that should arrive once, when the person scrolls to it, and then stay.", Stage: InViewStage },
  { id: "mp-animated-group", name: "Animated Group", group: "motion-primitives", libs: "Motion Primitives", file: "src/components/ui/animated-group.tsx", install: INSTALL.mpAnimatedGroup,
    when: "Reach for it for the pieces of something the person just opened, so they arrive in order instead of all at once.", Stage: GroupStage },
  { id: "mp-spotlight", name: "Spotlight", group: "motion-primitives", libs: "Motion Primitives", file: "src/components/ui/spotlight.tsx", install: INSTALL.mpSpotlight,
    when: "Reach for it on a card that opens, so a soft light follows the pointer and shows that it will respond.", Stage: SpotStage },
  { id: "mp-border-trail", name: "Border Trail", group: "motion-primitives", libs: "Motion Primitives", file: "src/components/ui/border-trail.tsx", install: INSTALL.mpBorderTrail,
    when: "Reach for it only on a thing that is running right now, so a line travels its edge until the work stops.", Stage: TrailStage },
  { id: "mp-text-shimmer", name: "Text Shimmer", group: "motion-primitives", libs: "Motion Primitives", file: "src/components/ui/text-shimmer.tsx", install: INSTALL.mpTextShimmer,
    when: "Reach for it for the one-word label of something in progress, and swap it for plain text the moment the work ends.", Stage: ShimmerStage },
  { id: "mp-transition-panel", name: "Transition Panel", group: "motion-primitives", libs: "Motion Primitives", file: "src/components/ui/transition-panel.tsx", install: INSTALL.mpTransitionPanel,
    when: "Reach for it when the person picks another view by click, so the old content leaves and the new one arrives in place.", Stage: PanelStage },
  { id: "mp-scroll-progress", name: "Scroll Progress", group: "motion-primitives", libs: "Motion Primitives", file: "src/components/ui/scroll-progress.tsx", install: INSTALL.mpScrollProgress,
    when: "Reach for it on a long page or a long scroll region, to show how far through it the person has read.", Stage: ScrollStage },
  { id: "mp-magnetic", name: "Magnetic", group: "motion-primitives", libs: "Motion Primitives", file: "src/components/ui/magnetic.tsx", install: INSTALL.mpMagnetic,
    when: "Reach for it on the one primary action of a screen, once at most, so it leans toward a pointer that comes near.", Stage: MagnetStage },
];
