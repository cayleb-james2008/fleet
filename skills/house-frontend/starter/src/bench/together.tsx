// Pairings: two or more libraries doing one job together, and nothing more than that.
import { useState } from "react";
import { Minus, Plus, X } from "lucide-react";
import {
  KanbanBoard, KanbanCard, KanbanCards, KanbanHeader, KanbanProvider, useKanbanCardDescription,
} from "@/components/kibo-ui/kanban";
import { Expandable, ExpandableContent, ExpandableTrigger } from "@/components/ui/expandable";
import { SlidingNumber } from "@/components/ui/sliding-number";
import { TextMorph } from "@/components/ui/text-morph";
import {
  MorphingDialog, MorphingDialogClose, MorphingDialogContainer, MorphingDialogContent, MorphingDialogDescription,
  MorphingDialogTitle, MorphingDialogTrigger,
} from "@/components/ui/morphing-dialog";
import { SparkAreaChart } from "@/components/SparkChart/SparkChart";
import { CategoryBar } from "@/components/CategoryBar/CategoryBar";
import { Badge } from "@/components/ui/badge";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { FocusSheet } from "@/chrome/FocusSheet";
import { INSTALL, tremor } from "./install";
import { KEYS, useBenchSensors, type Item } from "./kibo";
import { Readout, type Specimen } from "./kit";

function UnderStage() {
  const [n, setN] = useState(3);
  const labels = ["Few", "Some", "Many"];
  return (
    <Expandable expandDirection="vertical" expandBehavior="push" className="w-72">
      {({ isExpanded }) => (
        <section aria-label="Counter" className="rounded-2xl border border-hairline bg-surface p-4">
          <ExpandableTrigger data-specimen-action aria-label="Counter, show it" aria-expanded={isExpanded} className="rounded-lg text-sm text-ink-2 outline-none focus-visible:ring-2 focus-visible:ring-blue">Open the counter</ExpandableTrigger>
          <ExpandableContent preset="fade">
            <div className="flex items-center justify-between gap-3 pt-3">
              <Button variant="outline" size="icon" aria-label="Less" onClick={() => setN((x) => Math.max(0, x - 1))}><Minus className="size-4" strokeWidth={1.5} /></Button>
              <span className="font-mono text-title font-medium"><SlidingNumber value={n} /></span>
              <TextMorph as="span" className="w-14 text-sm text-ink-2">{labels[n < 3 ? 0 : n < 6 ? 1 : 2]}</TextMorph>
              <Button variant="outline" size="icon" aria-label="More" data-more onClick={() => setN((x) => x + 1)}><Plus className="size-4" strokeWidth={1.5} /></Button>
            </div>
          </ExpandableContent>
        </section>
      )}
    </Expandable>
  );
}

const COLS = [{ id: "a", name: "Column A" }, { id: "b", name: "Column B" }];
function CossCard({ item }: { item: Item }) {
  const describedBy = useKanbanCardDescription();
  return (
    <div className="flex items-center justify-between gap-2 p-3">
      <button type="button" aria-describedby={describedBy} className="min-w-0 flex-1 cursor-pointer rounded-md text-left text-ui font-medium outline-none focus-visible:ring-2 focus-visible:ring-blue">{item.name}</button>
      <Avatar style={{ ["--avatar-size" as string]: "24px" }}><AvatarFallback className="bg-av-sky-bg text-xs font-medium text-av-sky-fg">{item.name.slice(-1)}</AvatarFallback></Avatar>
    </div>
  );
}
function CossInKiboStage() {
  const [data, setData] = useState<Item[]>([{ id: "t-1", name: "Card 1", column: "a" }, { id: "t-2", name: "Card 2", column: "b" }]);
  const sensors = useBenchSensors();
  const add = (column: string) => setData((d) => [...d, { id: `t-${d.length + 1}`, name: `Card ${d.length + 1}`, column }]);
  return (
    <div className="w-full min-w-0 overflow-x-auto pb-2">
      <KanbanProvider columns={COLS} data={data} onDataChange={setData as never} sensors={sensors} accessibility={{ screenReaderInstructions: { draggable: KEYS } }} className="min-w-[420px] items-start">
        {(column) => (
          <KanbanBoard key={column.id} id={column.id} className="h-auto divide-y-0 rounded-2xl border-0 bg-track p-0 shadow-none ring-0 data-[over=true]:ring-0">
            <KanbanHeader className="flex items-center gap-2 p-3 pb-2 text-ui font-medium text-ink">
              {column.name}<Badge variant="secondary" size="sm" data-count>{data.filter((d) => d.column === column.id).length}</Badge>
              <Button className="ml-auto" size="icon-xs" variant="ghost" aria-label={`Add a card to ${column.name}`} data-specimen-action={column.id === "a" ? "" : undefined} onClick={() => add(column.id)}><Plus strokeWidth={1.5} /></Button>
            </KanbanHeader>
            <KanbanCards id={column.id}>
              {(item: Item) => (
                <KanbanCard key={item.id} {...item} className="gap-0 rounded-card border-hairline bg-surface p-0 shadow-card"><CossCard item={item} /></KanbanCard>
              )}
            </KanbanCards>
          </KanbanBoard>
        )}
      </KanbanProvider>
    </div>
  );
}

const TREND = [3, 5, 4, 8, 6, 9, 7, 11, 10, 13].map((v, i) => ({ x: i + 1, v }));
function TremorMorphStage() {
  return (
    <MorphingDialog transition={{ type: "spring", bounce: 0.05, duration: 0.3 }}>
      <MorphingDialogTrigger thing="together-tremor-morph" className="block w-60 border border-hairline bg-surface p-4 text-left shadow-card" style={{ borderRadius: 14 }}>
        <span className="text-sm text-ink-2">Trend</span>
        <SparkAreaChart data={TREND} categories={["v"]} index="x" colors={["blue"]} fill="none" className="mt-2 h-10 w-full" />
      </MorphingDialogTrigger>
      <MorphingDialogContainer>
        <MorphingDialogContent style={{ borderRadius: 20 }} className="relative w-[min(480px,calc(100vw-32px))] border border-hairline bg-surface p-5 text-ink shadow-lift">
          <MorphingDialogClose className="absolute right-3 top-3 grid size-9 place-items-center rounded-lg text-icon hover:bg-board focus-visible:outline-2 focus-visible:outline-blue"><X className="size-4" strokeWidth={1.5} /></MorphingDialogClose>
          <MorphingDialogTitle className="text-title font-medium">Trend</MorphingDialogTitle>
          <MorphingDialogDescription className="mt-1 text-sm text-ink-2">The small chart grew into this one, with a split bar under it.</MorphingDialogDescription>
          <SparkAreaChart data={TREND} categories={["v"]} index="x" colors={["blue"]} fill="none" className="mt-4 h-32 w-full" />
          <div className="mt-4"><CategoryBar values={[50, 30, 20]} colors={["blue", "emerald", "amber"]} showLabels={false} /></div>
        </MorphingDialogContent>
      </MorphingDialogContainer>
    </MorphingDialog>
  );
}

function SheetStage() {
  return (
    <div className="flex flex-col items-center gap-3">
      <FocusSheet
        thing="together-focus-sheet"
        triggerClassName="block w-60 border border-hairline bg-surface text-left shadow-card"
        radius={14}
        trigger={<span className="flex flex-col gap-1 p-4"><span className="text-ui font-medium">Card</span><span className="text-sm text-ink-2">Press to open it</span></span>}
        body={({ Title, Sub, Desc, Close }) => (
          <div className="flex flex-col gap-3 p-5">
            <header className="flex items-start gap-3">
              <div className="min-w-0 flex-1"><Title className="text-title font-medium text-ink">Sheet</Title><Sub className="text-sm text-ink-2">A dialog on a desktop, a drawer on a phone</Sub></div>
              <Close />
            </header>
            <Desc className="text-sm text-ink-2">One body, written once. At 640 px and wider it grows out of the card; below that Vaul lifts it from the bottom with two snap points.</Desc>
          </div>
        )}
      />
      <Readout>narrow the window below 640 px to see the Vaul form</Readout>
    </div>
  );
}

export const TOGETHER: Specimen[] = [
  { id: "together-motion-under", name: "Motion under Motion Primitives and Cult UI", group: "together", libs: "Motion + Motion Primitives + Cult UI", file: "src/bench/together.tsx", install: [...INSTALL.cultIsland, ...INSTALL.mp],
    when: "Reach for this pairing when a folded tile reveals live numbers: the Cult spring opens it and the Motion Primitives digits and letters move on the same Motion engine and the same reduced-motion setting.", Stage: UnderStage },
  { id: "together-coss-in-kibo", name: "COSS UI primitives inside a Kibo UI kanban", group: "together", libs: "COSS UI + Kibo UI", file: "src/bench/together.tsx", install: [...INSTALL.kiboKanban, ...INSTALL.cossButton],
    when: "Reach for this pairing when a working widget needs the compact parts: Kibo moves the cards, COSS supplies the count badge, the add key and the face.", Stage: CossInKiboStage, wide: true },
  { id: "together-tremor-morph", name: "A Tremor chart inside a card that morphs open", group: "together", libs: "Tremor + Motion Primitives", file: "src/bench/together.tsx", install: [...tremor("src/components/SparkChart/SparkChart.tsx", "charts"), ...INSTALL.mp],
    when: "Reach for this pairing when a small trend should open into its fuller picture without the person losing where it came from.", Stage: TremorMorphStage },
  { id: "together-focus-sheet", name: "FocusSheet: Vaul as the phone form of the morphing dialog", group: "together", libs: "Vaul + Motion Primitives (house piece)", file: "src/chrome/FocusSheet.tsx", install: [...INSTALL.mp, ...INSTALL.engines],
    when: "Reach for this pairing for every item that opens into a detail: one body, a morphing dialog where there is room and a Vaul drawer where there is a thumb.", Stage: SheetStage },
];
