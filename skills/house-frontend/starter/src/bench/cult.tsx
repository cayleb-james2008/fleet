// Cult UI: design-engineer blocks, spring physics and dynamic morphing cards.
import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { TextureButton } from "@/components/ui/texture-button";
import DynamicIsland, { DynamicContainer, DynamicIslandProvider, SIZE_PRESETS, useDynamicIslandSize } from "@/components/ui/dynamic-island";
import { Expandable, ExpandableContent, ExpandableTrigger } from "@/components/ui/expandable";
import { cn } from "@/lib/utils";
import { INSTALL } from "./install";
import { Readout, type Specimen } from "./kit";

function TextureStage() {
  const [n, setN] = useState(0);
  return (
    <div className="flex flex-col items-center gap-3">
      <div className="flex items-center gap-3">
        <TextureButton variant="primary" data-specimen-action onClick={() => setN((x) => x + 1)} className="min-h-11 w-auto motion-safe:active:translate-y-px motion-safe:active:scale-[0.97]">Press</TextureButton>
        <TextureButton variant="primary" size="sm" onClick={() => setN((x) => x + 1)} className="min-h-11 w-auto motion-safe:active:translate-y-px motion-safe:active:scale-[0.97]">Small</TextureButton>
      </div>
      <Readout id="value">pressed {n} {n === 1 ? "time" : "times"}</Readout>
    </div>
  );
}

function IslandInner() {
  const { state, dispatch } = useDynamicIslandSize();
  const big = state.size === SIZE_PRESETS.EVENT;
  return (
    <div className="flex w-full flex-col items-center gap-3">
      <div className="flex h-[64px] w-full items-start justify-center [&_#bench-island]:max-w-full">
        <DynamicIsland id="bench-island">
          <DynamicContainer className="grid h-full w-full place-items-center px-4 text-sm">{big ? "An event, announced" : "A live sentence"}</DynamicContainer>
        </DynamicIsland>
      </div>
      <button type="button" data-specimen-action onClick={() => dispatch({ type: "SET_SIZE", newSize: big ? SIZE_PRESETS.SENTENCE : SIZE_PRESETS.EVENT })}
        className="h-10 cursor-pointer rounded-lg border border-hairline bg-surface px-3 text-sm font-medium outline-none hover:bg-board focus-visible:ring-2 focus-visible:ring-blue motion-safe:active:scale-[0.98]">
        Morph it
      </button>
      <Readout id="value">size: {big ? "event" : "sentence"}</Readout>
    </div>
  );
}
const IslandStage = () => <DynamicIslandProvider initialSize={SIZE_PRESETS.SENTENCE}><IslandInner /></DynamicIslandProvider>;

function ExpandStage() {
  return (
    <Expandable expandDirection="vertical" expandBehavior="push" className="w-64">
      {({ isExpanded }) => (
        <section aria-label="Expandable section" className="rounded-2xl border border-hairline bg-surface p-4">
          <ExpandableTrigger data-specimen-action aria-label="Section, show the lines" aria-expanded={isExpanded} className="flex items-center justify-between gap-3 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-blue">
            <span className="text-sm text-ink-2">Section</span>
            <ChevronDown className={cn("size-4 text-icon transition-transform motion-reduce:transition-none", isExpanded && "rotate-180")} strokeWidth={1.5} aria-hidden />
          </ExpandableTrigger>
          <ExpandableContent preset="fade">
            <ul className="mt-3 flex flex-col gap-2 border-t border-hairline pt-3 text-sm">
              <li className="flex justify-between"><span>Line one</span><span className="font-mono">12</span></li>
              <li className="flex justify-between"><span>Line two</span><span className="font-mono">34</span></li>
            </ul>
          </ExpandableContent>
        </section>
      )}
    </Expandable>
  );
}

export const CULT: Specimen[] = [
  { id: "cult-texture-button", name: "Texture Button", group: "cult", libs: "Cult UI", file: "src/components/ui/texture-button.tsx", install: INSTALL.cultTexture,
    when: "Reach for it for the one primary action of a view, a key with travel that sinks when pressed; use it once.", Stage: TextureStage },
  { id: "cult-dynamic-island", name: "Dynamic Island", group: "cult", libs: "Cult UI", file: "src/components/ui/dynamic-island.tsx", install: INSTALL.cultIsland,
    when: "Reach for it for one live line that must grow with a spring when the system has something to say, then settle back.", Stage: IslandStage },
  { id: "cult-expandable", name: "Expandable", group: "cult", libs: "Cult UI", file: "src/components/ui/expandable.tsx", install: INSTALL.cultIsland,
    when: "Reach for it for a tile whose detail stays folded until asked for, so it pushes its neighbours instead of covering them.", Stage: ExpandStage },
];
