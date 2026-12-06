// Kibo UI: complex functional widgets (kanban, gantt, calendars, pill groups).
import { useEffect, useRef, useState } from "react";
import { MouseSensor, KeyboardSensor, TouchSensor, useSensor, useSensors } from "@dnd-kit/core";
import { addDays, differenceInDays, startOfDay } from "date-fns";
import {
  KanbanBoard, KanbanCard, KanbanCards, KanbanHeader, KanbanProvider, useKanbanCardDescription,
} from "@/components/kibo-ui/kanban";
import {
  GanttFeatureList, GanttFeatureListGroup, GanttFeatureRow, GanttHeader, GanttProvider, GanttTimeline, GanttToday, type GanttFeature,
} from "@/components/kibo-ui/gantt";
import {
  CalendarBody, CalendarDatePagination, CalendarHeader, CalendarProvider, useCalendarMonth, useCalendarYear,
} from "@/components/kibo-ui/calendar";
import { Pill, PillAvatar, PillButton, PillDelta, PillIndicator, PillStatus } from "@/components/kibo-ui/pill";
import { AvatarStack } from "@/components/kibo-ui/avatar-stack";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { INSTALL } from "./install";
import { Readout, type Specimen } from "./kit";

export const KEYS = "Press Enter to pick it. Press D to lift it, the arrow keys to move it, D to drop it, Escape to cancel.";

/** Keyboard drag starts on D (Space and Enter stay free to open the card). Same sensors in every kanban on the bench. */
export function useBenchSensors() {
  return useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 6 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 200, tolerance: 6 } }),
    useSensor(KeyboardSensor, { keyboardCodes: { start: ["KeyD"], cancel: ["Escape"], end: ["KeyD", "Enter"] } }),
  );
}

export type Item = { id: string; name: string; column: string };
export const COLUMNS = [{ id: "a", name: "Column A" }, { id: "b", name: "Column B" }, { id: "c", name: "Column C" }];
export const ITEMS: Item[] = [
  { id: "k-1", name: "Card 1", column: "a" }, { id: "k-2", name: "Card 2", column: "a" },
  { id: "k-3", name: "Card 3", column: "b" },
];

function Face({ item, onPick }: { item: Item; onPick: (id: string) => void }) {
  const describedBy = useKanbanCardDescription();
  return (
    <button type="button" data-specimen-action aria-describedby={describedBy} onClick={() => onPick(item.id)}
      className="block w-full cursor-pointer rounded-card p-4 text-left text-ui font-medium text-ink outline-none focus-visible:ring-2 focus-visible:ring-blue">
      {item.name}
    </button>
  );
}

function KanbanStage() {
  const [data, setData] = useState<Item[]>(ITEMS);
  const [picked, setPicked] = useState("none");
  const sensors = useBenchSensors();
  return (
    <div className="flex w-full min-w-0 flex-col gap-3">
      <div className="-mx-1 overflow-x-auto px-1 pb-2">
        <KanbanProvider columns={COLUMNS} data={data} onDataChange={setData as never} sensors={sensors} accessibility={{ screenReaderInstructions: { draggable: KEYS } }} className="min-w-[640px] items-start">
          {(column) => (
            <KanbanBoard key={column.id} id={column.id} className="h-auto divide-y-0 rounded-2xl border-0 bg-track p-0 shadow-none ring-0 data-[over=true]:ring-0">
              <KanbanHeader className="p-3 pb-2 text-ui font-medium text-ink">{column.name}</KanbanHeader>
              <KanbanCards id={column.id}>
                {(item: Item) => (
                  <KanbanCard key={item.id} {...item} className="gap-0 rounded-card border-hairline bg-surface p-0 shadow-card">
                    <Face item={item} onPick={(id) => setPicked(data.find((d) => d.id === id)?.name ?? "none")} />
                  </KanbanCard>
                )}
              </KanbanCards>
            </KanbanBoard>
          )}
        </KanbanProvider>
      </div>
      <Readout id="value">picked: {picked}</Readout>
    </div>
  );
}

const DAY_PX = 50;
function ScrollToToday() {
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const scroller = ref.current?.closest<HTMLElement>(".gantt");
    if (!scroller) return;
    const t = setTimeout(() => {
      const first = new Date(new Date().getFullYear() - 1, 0, 1);
      scroller.scrollLeft = Math.max(0, (differenceInDays(startOfDay(new Date()), first) - 5) * DAY_PX);
    }, 50);
    return () => clearTimeout(t);
  }, []);
  return <span ref={ref} hidden />;
}

function GanttStage() {
  const today = startOfDay(new Date());
  const status = { id: "s", name: "Strip", color: "var(--blue)" };
  const strips: (GanttFeature & { group: string })[] = [
    { id: "g1", name: "Strip 1", startAt: addDays(today, -4), endAt: addDays(today, 2), group: "Lane A", status },
    { id: "g2", name: "Strip 2", startAt: addDays(today, 3), endAt: addDays(today, 8), group: "Lane A", status },
    { id: "g3", name: "Strip 3", startAt: addDays(today, -4), endAt: addDays(today, 1), group: "Lane B", status },
    { id: "g4", name: "Strip 4", startAt: addDays(today, 0), endAt: addDays(today, 5), group: "Lane B", status },
  ];
  const [picked, setPicked] = useState("none");
  const groups = ["Lane A", "Lane B"];
  const laneHeight = 60 + groups.length * (36 + 2 * 36 + 16) + 20;
  return (
    <div className="flex w-full min-w-0 flex-col gap-3">
      <GanttProvider range="daily" zoom={100} className="rounded-xl border border-hairline bg-surface">
        <div className="contents" style={{ ["--lane-h" as string]: `${laneHeight}px` }}>
          <GanttTimeline className="min-h-[var(--lane-h)]">
            <GanttHeader />
            <GanttFeatureList className="w-full">
              {groups.map((g) => (
                <GanttFeatureListGroup key={g}>
                  <span className="pointer-events-none sticky left-2 z-10 -mt-[30px] mb-[6px] ml-2 block h-6 w-fit rounded-md bg-surface px-2 text-xs font-medium uppercase leading-6 tracking-label text-ink-2">{g}</span>
                  <GanttFeatureRow features={strips.filter((s) => s.group === g)}>
                    {(f) => (
                      <button type="button" data-specimen-action aria-pressed={picked === f.name} onClick={() => setPicked(f.name)} className="flex h-full w-full min-w-0 cursor-pointer items-center gap-2 rounded-md text-left outline-none focus-visible:ring-2 focus-visible:ring-blue">
                        <span aria-hidden className="size-2 shrink-0 rounded-full bg-blue" />
                        <span className="min-w-0 flex-1 truncate text-xs font-medium text-ink">{f.name}</span>
                      </button>
                    )}
                  </GanttFeatureRow>
                </GanttFeatureListGroup>
              ))}
            </GanttFeatureList>
            <GanttToday />
          </GanttTimeline>
          <ScrollToToday />
        </div>
      </GanttProvider>
      <Readout id="value">picked: {picked}</Readout>
    </div>
  );
}

function MonthLabel() {
  const [m] = useCalendarMonth();
  const [y] = useCalendarYear();
  return <span data-month className="min-w-32 text-ui font-medium" aria-live="polite">{new Date(y, m, 1).toLocaleString("en-US", { month: "long" })} {y}</span>;
}

function CalendarStage() {
  const now = new Date();
  const status = { id: "s", name: "Item", color: "var(--blue)" };
  const on = (d: number, i: number): GanttFeature => ({ id: `c${i}`, name: `Item ${i}`, startAt: new Date(now.getFullYear(), now.getMonth(), d), endAt: new Date(now.getFullYear(), now.getMonth(), d), status });
  const features = [on(4, 1), on(11, 2), on(11, 3), on(21, 4)];
  return (
    <CalendarProvider className="w-full min-w-0 gap-3">
      <div className="flex items-center justify-between"><MonthLabel /><div data-actions><CalendarDatePagination /></div></div>
      <div className="overflow-x-auto">
        <section aria-label="Month" className="min-w-[640px] overflow-hidden rounded-xl border border-hairline bg-surface">
          <CalendarHeader />
          <CalendarBody features={features}>
            {({ feature }) => <span className="block truncate rounded-md bg-pill-active-bg px-1.5 py-0.5 text-xs font-medium text-pill-active-fg">{feature.name}</span>}
          </CalendarBody>
        </section>
      </div>
    </CalendarProvider>
  );
}

function PillStage() {
  const [pills, setPills] = useState(["Pill 1", "Pill 2", "Pill 3"]);
  return (
    <div className="flex flex-col items-center gap-3">
      <div className="flex flex-wrap justify-center gap-2">
        {pills.map((p) => (
          <Pill key={p} className="bg-track py-1.5 text-sm text-ink">
            {p}
            <PillButton data-specimen-action aria-label={`Remove ${p}`} onClick={() => setPills((x) => x.filter((y) => y !== p))}><X className="size-3" strokeWidth={1.5} /></PillButton>
          </Pill>
        ))}
      </div>
      <div className="flex flex-wrap justify-center gap-2">
        <Pill className="bg-track py-1.5 text-sm text-ink"><PillAvatar fallback="A" className="size-5 text-xs" />Avatar</Pill>
        <Pill className="bg-track py-1.5 text-sm text-ink"><PillStatus className="border-hairline"><PillIndicator variant="success" />Status</PillStatus>Done</Pill>
        <Pill className="bg-track py-1.5 text-sm text-ink">Delta <span className="inline-flex items-center gap-0.5 font-mono text-xs text-ink-2"><PillDelta delta={3} />+3</span></Pill>
      </div>
      {pills.length < 3 && <Button size="sm" variant="outline" onClick={() => setPills(["Pill 1", "Pill 2", "Pill 3"])}>Put them back</Button>}
      <Readout id="value">{pills.length} pills</Readout>
    </div>
  );
}

function StackStage() {
  return (
    <AvatarStack size={36}>
      {[["A", "bg-av-rose-bg text-av-rose-fg"], ["B", "bg-av-violet-bg text-av-violet-fg"], ["C", "bg-av-sky-bg text-av-sky-fg"], ["D", "bg-av-grey-bg text-av-grey-fg"]].map(([l, t]) => (
        <Avatar key={l} style={{ ["--avatar-size" as string]: "36px" }}><AvatarFallback className={cn("text-xs font-medium", t)}>{l}</AvatarFallback></Avatar>
      ))}
    </AvatarStack>
  );
}

export const KIBO: Specimen[] = [
  { id: "kibo-kanban", name: "Kanban", group: "kibo", libs: "Kibo UI", file: "src/components/kibo-ui/kanban/index.tsx", install: INSTALL.kiboKanban, wide: true,
    when: "Reach for it when stages are the job and a card moves between them; here Enter picks a card and D lifts it, arrows move it, D drops it.", Stage: KanbanStage },
  { id: "kibo-gantt", name: "Gantt", group: "kibo", libs: "Kibo UI", file: "src/components/kibo-ui/gantt/index.tsx", install: INSTALL.kiboGantt, wide: true,
    when: "Reach for it when time or sequence is the job: strips on lanes against a day scale, with a mark for today; its finest unit is one day.", Stage: GanttStage },
  { id: "kibo-calendar", name: "Calendar", group: "kibo", libs: "Kibo UI", file: "src/components/kibo-ui/calendar/index.tsx", install: INSTALL.kiboGantt, wide: true,
    when: "Reach for it when the things are dated and the month is the map of them, with items sitting on their day.", Stage: CalendarStage },
  { id: "kibo-pill", name: "Pill, Pill Avatar, Pill Delta, Pill Status", group: "kibo", libs: "Kibo UI", file: "src/components/kibo-ui/pill/index.tsx", install: INSTALL.kiboGantt,
    when: "Reach for them for a group of small facts or filters, each a pill that can carry a face, a status dot, a change arrow or a remove key.", Stage: PillStage },
  { id: "kibo-avatar-stack", name: "Avatar Stack", group: "kibo", libs: "Kibo UI", file: "src/components/kibo-ui/avatar-stack/index.tsx", install: INSTALL.kiboKanban,
    when: "Reach for it to show who is on a thing in the room of one face, overlapped with a ring.", Stage: StackStage, still: "faces have nothing to press" },
];
