// The house pieces in src/chrome and src/parts.tsx, shown as parts. They are optional: many products will not need
// a dock or an island. Nothing here is a layout.
import { useState } from "react";
import { toast } from "sonner";
import { Bell, Circle, Hexagon, Moon, Plus, Square, Triangle } from "lucide-react";
import { HouseDock } from "@/chrome/Dock";
import { Island, type IslandEvent } from "@/chrome/Island";
import { Chip, Figure, Tile, Unit } from "@/chrome/Instrument";
import { useTheme } from "@/chrome/theme";
import { Count, Dot, People, PersonAvatar, PhasePill, ProgressChip, Tag, type PhaseTone, type Person } from "@/parts";
import { SparkAreaChart } from "@/components/SparkChart/SparkChart";
import { Button } from "@/components/ui/button";
import { INSTALL } from "./install";
import { Readout, type Specimen } from "./kit";

function DockStage() {
  const keys = [
    { id: "one", label: "One", Icon: Circle, hint: "The first place" },
    { id: "two", label: "Two", Icon: Square, hint: "The second place" },
    { id: "three", label: "Three", Icon: Triangle, hint: "The third place" },
    { id: "four", label: "Four", Icon: Hexagon, hint: "The fourth place" },
  ];
  const [on, setOn] = useState("one");
  const [n, setN] = useState(0);
  return (
    <div className="flex w-full flex-col items-center gap-3">
      <div data-actions className="w-full"><HouseDock inline keys={keys} active={on} onSelect={setOn} action={{ label: "Action", Icon: Plus, onClick: () => setN((x) => x + 1) }} /></div>
      <Readout id="value">key: {on}; action pressed {n}</Readout>
    </div>
  );
}

const WORDS = [{ id: "w1", label: "Alpha" }, { id: "w2", label: "Beta" }, { id: "w3", label: "Gamma" }];
function IslandStage() {
  const { toggle } = useTheme();
  const [query, setQuery] = useState("");
  const [event, setEvent] = useState<IslandEvent>(null);
  const [opened, setOpened] = useState("none");
  const q = query.trim().toLowerCase();
  return (
    <div className="flex w-full flex-col items-center gap-3">
      <Island inline sentence="A live sentence about the product" event={event} noun="words" query={query} onQuery={setQuery}
        items={WORDS.filter((w) => !q || w.label.toLowerCase().includes(q) || w.id.includes(q))}
        commands={[{ id: "theme", label: "Switch theme", Icon: Moon, run: toggle }, { id: "toast", label: "Fire a toast", Icon: Bell, run: () => toast("A command ran") }]}
        onOpenItem={(id) => setOpened(WORDS.find((w) => w.id === id)?.label ?? "none")} />
      <Button variant="outline" data-specimen-action onClick={() => setEvent({ id: Date.now(), text: "A system event, announced" })}>Announce an event</Button>
      <Readout id="value">opened: {opened}; Ctrl+K or Cmd+K opens the search</Readout>
    </div>
  );
}

function InstrumentStage() {
  const [n, setN] = useState(128);
  return (
    <div className="flex w-full max-w-xs flex-col gap-3">
      <Tile label="Tile" chip={<Chip>+{n - 120}</Chip>}>
        <div><Figure value={n} size="md" group="," /><Unit>units</Unit></div>
        <SparkAreaChart data={[3, 5, 4, 8, 6, 9, 7].map((v, i) => ({ x: i, v }))} categories={["v"]} index="x" colors={["blue"]} fill="none" className="h-12 w-full" />
      </Tile>
      <Button variant="outline" data-specimen-action onClick={() => setN((x) => x + 7)}>Add 7</Button>
    </div>
  );
}

const PEOPLE: Person[] = [
  { initials: "A", name: "Face A", tone: "rose" }, { initials: "B", name: "Face B", tone: "violet" },
  { initials: "C", name: "Face C", tone: "sky" }, { initials: "D", name: "Face D", tone: "grey" },
];
const PHASES: [string, PhaseTone][] = [["Idle", "inactive"], ["Working", "info"], ["Checking", "warn"], ["Ready", "active"]];
function PartsStage() {
  const [i, setI] = useState(0);
  const [phase, tone] = PHASES[i % PHASES.length];
  return (
    <div className="flex flex-col items-center gap-4">
      <div className="flex flex-wrap items-center justify-center gap-2">
        <Tag k="plan">Plan</Tag><Tag k="ops">Ops</Tag><Tag k="design">Design</Tag><Tag k="research">Research</Tag><Tag k="mint">Mint</Tag><Tag k="dev">Dev</Tag>
      </div>
      <div className="flex items-center gap-3">
        <PhasePill phase={phase} tone={tone} />
        <Count n={i + 1} />
        <ProgressChip done={i % 5} size={4} />
        <span className="flex items-center gap-1.5 text-sm"><Dot className="bg-dot-green" />Dot</span>
      </div>
      <div className="flex items-center gap-4"><People people={PEOPLE} size={28} /><PersonAvatar p={PEOPLE[0]} size={28} /><People people={[]} /></div>
      <Button variant="outline" data-specimen-action onClick={() => setI((x) => x + 1)}>Advance</Button>
    </div>
  );
}

export const HOUSE: Specimen[] = [
  { id: "house-dock", name: "Dock (HouseDock)", group: "house", libs: "house piece on Motion Primitives, Motion and Cult UI", file: "src/chrome/Dock.tsx", install: INSTALL.mpDock,
    when: "Reach for it only when the product has four to six real places to go; it floats at the bottom, its highlight glides, and it holds the one primary action.", Stage: DockStage },
  { id: "house-island", name: "Island (search and one live sentence)", group: "house", libs: "house piece on Cult UI and COSS UI", file: "src/chrome/Island.tsx", install: INSTALL.cultIsland,
    when: "Reach for it only when the product has one live sentence worth keeping in view and a list worth searching; it opens into search and commands on Ctrl+K.", Stage: IslandStage },
  { id: "house-instrument", name: "Instrument tile (Tile, Figure, Chip, Unit)", group: "house", libs: "house piece on Tremor and Motion Primitives", file: "src/chrome/Instrument.tsx", install: INSTALL.mp,
    when: "Reach for it only when the person reads state before acting; a tile is one Tremor part with its figure in Geist Mono, rolling when it changes.", Stage: InstrumentStage },
  { id: "house-parts", name: "Parts skins (Tag, Count, Dot, PhasePill, ProgressChip, avatars)", group: "house", libs: "house skins on COSS UI, Motion Primitives and Kibo UI", file: "src/parts.tsx", install: INSTALL.coss,
    when: "Reach for them whenever a card or row needs a category, a count, a state word or faces, so the same need looks the same in every product.", Stage: PartsStage },
];
