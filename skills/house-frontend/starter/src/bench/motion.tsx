// Motion (motion.dev), the engine: interruptible springs, layoutId gliding hovers and FLIP layout math.
import { useState } from "react";
import { motion } from "motion/react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { INSTALL } from "./install";
import { Readout, type Specimen } from "./kit";

// Library values: transforms default to a stiffness 500, damping 25 spring (references/motion.md section 3).
const SPRING = { type: "spring", stiffness: 500, damping: 25 } as const;
const SETTLE = { type: "spring", stiffness: 500, damping: 35 } as const;

function SpringStage() {
  const [side, setSide] = useState<"left" | "right">("left");
  return (
    <div className="flex flex-col items-center gap-3">
      <div className="relative h-12 w-[260px] max-w-full rounded-xl bg-track">
        <motion.div data-puck={side} drag="x" dragConstraints={{ left: 0, right: 204 }} dragElastic={0.15} animate={{ x: side === "left" ? 0 : 204 }} transition={SPRING}
          className="absolute left-1 top-1 h-10 w-12 cursor-grab rounded-lg bg-surface shadow-raised active:cursor-grabbing" />
      </div>
      <Button variant="outline" data-specimen-action onClick={() => setSide((s) => (s === "left" ? "right" : "left"))}>Send it {side === "left" ? "right" : "left"}</Button>
      <Readout id="value">target: {side}</Readout>
    </div>
  );
}

function GlideStage() {
  const [hot, setHot] = useState<string | null>(null);
  const items = ["A", "B", "C", "D"];
  return (
    <div className="flex flex-col items-center gap-3">
      <div role="group" aria-label="Glide" data-hot={hot ?? ""} className="flex gap-1" onMouseLeave={() => setHot(null)}>
        {items.map((id) => (
          <button key={id} type="button" data-specimen-action onMouseEnter={() => setHot(id)} onFocus={() => setHot(id)} onBlur={() => setHot(null)}
            className="relative h-11 min-w-14 cursor-pointer rounded-lg px-3 text-sm font-medium text-ink outline-none focus-visible:ring-2 focus-visible:ring-blue">
            {hot === id && <motion.span layoutId="bench-glide" aria-hidden className="absolute inset-0 rounded-lg bg-track" transition={SETTLE} />}
            <span className="relative">{id}</span>
          </button>
        ))}
      </div>
      <Readout id="value">highlight on: {hot ?? "none"}</Readout>
    </div>
  );
}

function FlipStage() {
  const [order, setOrder] = useState([1, 2, 3, 4, 5]);
  return (
    <div className="flex w-full max-w-xs flex-col items-center gap-3">
      <ul className="flex w-full flex-col gap-1.5" aria-label="Items">
        {order.map((n) => (
          <motion.li key={n} layout transition={SETTLE} className={cn("flex h-9 items-center rounded-lg border border-hairline bg-surface px-3 font-mono text-sm shadow-card")}>Item {n}</motion.li>
        ))}
      </ul>
      <Button variant="outline" data-specimen-action onClick={() => setOrder((o) => [...o.slice(1), o[0]])}>Rotate the list</Button>
      <Readout id="value">first: Item {order[0]}</Readout>
    </div>
  );
}

export const MOTION: Specimen[] = [
  { id: "motion-spring", name: "Spring, interruptible", group: "motion", libs: "Motion", file: "node_modules/motion (the package; no copied file)", install: INSTALL.engines,
    when: "Reach for it for anything the person can redirect mid-flight: press the key twice quickly and the box turns around carrying its speed.", Stage: SpringStage },
  { id: "motion-layoutid", name: "layoutId glide", group: "motion", libs: "Motion", file: "node_modules/motion (the package; no copied file)", install: INSTALL.engines,
    when: "Reach for it when one highlight should travel between items on hover or focus instead of switching on and off.", Stage: GlideStage },
  { id: "motion-flip", name: "Layout animation (FLIP)", group: "motion", libs: "Motion", file: "node_modules/motion (the package; no copied file)", install: INSTALL.engines,
    when: "Reach for it when items change place and each should slide from where it was to where it is, with no animation code of your own.", Stage: FlipStage },
];
