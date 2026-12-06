// Tremor (Raw, copied in): crisp, minimalist charts, sparklines and dense analytics cards.
import { useState } from "react";
import { Minus, Plus } from "lucide-react";
import { SparkAreaChart, SparkBarChart, SparkLineChart } from "@/components/SparkChart/SparkChart";
import { ProgressCircle } from "@/components/ProgressCircle/ProgressCircle";
import { Tracker } from "@/components/Tracker/Tracker";
import { BarList } from "@/components/BarList/BarList";
import { CategoryBar } from "@/components/CategoryBar/CategoryBar";
import { Tooltip } from "@/components/Tooltip/Tooltip";
import { Button } from "@/components/ui/button";
import { tremor } from "./install";
import { Readout, type Specimen } from "./kit";

const SERIES = [
  [3, 5, 4, 8, 6, 9, 7, 11, 10, 13],
  [12, 9, 10, 6, 7, 4, 5, 3, 4, 2],
  [4, 8, 3, 9, 2, 10, 5, 11, 6, 12],
];
const series = (n: number) => SERIES[n % SERIES.length].map((v, i) => ({ x: i + 1, value: v }));

function SparkStage() {
  const [n, setN] = useState(0);
  const data = series(n);
  return (
    <div className="flex w-full max-w-sm flex-col items-center gap-3">
      <div className="grid w-full grid-cols-3 gap-3">
        <SparkAreaChart data={data} categories={["value"]} index="x" colors={["blue"]} fill="none" className="h-14 w-full" />
        <SparkLineChart data={data} categories={["value"]} index="x" colors={["blue"]} className="h-14 w-full" />
        <SparkBarChart data={data} categories={["value"]} index="x" colors={["blue"]} className="h-14 w-full" />
      </div>
      <Button variant="outline" data-specimen-action onClick={() => setN((x) => x + 1)}>Redraw with other numbers</Button>
      <Readout id="value">series {(n % SERIES.length) + 1} of {SERIES.length}</Readout>
    </div>
  );
}

function RingStage() {
  const [v, setV] = useState(60);
  return (
    <div className="flex items-center gap-4">
      <Button variant="outline" size="icon-lg" aria-label="Lower" data-specimen-action onClick={() => setV((x) => Math.max(0, x - 10))}><Minus className="size-4" strokeWidth={1.5} /></Button>
      <ProgressCircle value={v} radius={44} strokeWidth={9}><span className="font-mono text-sm font-medium">{v}%</span></ProgressCircle>
      <Button variant="outline" size="icon-lg" aria-label="Raise" data-specimen-action onClick={() => setV((x) => Math.min(100, x + 10))}><Plus className="size-4" strokeWidth={1.5} /></Button>
    </div>
  );
}

const BLOCKS = ["bg-dot-green", "bg-dot-green", "bg-dot-green", "bg-dot-amber", "bg-dot-green", "bg-dot-green", "bg-unread", "bg-dot-green", "bg-dot-green", "bg-dot-green", "bg-dot-green", "bg-dot-green"];
function TrackerStage() {
  return (
    <div className="flex w-full max-w-sm flex-col gap-3">
      <Tracker data={BLOCKS.map((color, i) => ({ key: i, color, tooltip: `Block ${i + 1}` }))} className="h-8" />
      <Readout>9 of 12 blocks green, 1 amber, 1 red, 1 not run</Readout>
    </div>
  );
}

function BarListStage() {
  const [picked, setPicked] = useState("none");
  const data = [{ name: "Bar 1", value: 92 }, { name: "Bar 2", value: 61 }, { name: "Bar 3", value: 34 }];
  return (
    <div className="flex w-full max-w-sm flex-col gap-3">
      <div data-actions><BarList data={data} onValueChange={(p) => setPicked(p.name)} /></div>
      <Readout id="value">picked: {picked}</Readout>
    </div>
  );
}

function CategoryStage() {
  const [m, setM] = useState(35);
  return (
    <div className="flex w-full max-w-sm flex-col gap-3">
      <CategoryBar values={[40, 30, 20, 10]} colors={["blue", "emerald", "amber", "lime"]} marker={{ value: m, tooltip: `${m}`, showAnimation: false }} showLabels={false} />
      <div className="flex items-center justify-between gap-2">
        <Button variant="outline" size="sm" data-specimen-action onClick={() => setM((x) => (x >= 90 ? 5 : x + 15))}>Move the marker</Button>
        <Readout id="value">marker at {m}</Readout>
      </div>
    </div>
  );
}

function TooltipStage() {
  return (
    <Tooltip content="A Tremor tooltip, on hover or focus" asChild>
      <button type="button" data-specimen-action className="h-10 cursor-pointer rounded-lg border border-hairline bg-surface px-3 text-sm font-medium outline-none hover:bg-board focus-visible:ring-2 focus-visible:ring-blue">Hover or focus me</button>
    </Tooltip>
  );
}

const CH = "charts" as const;
export const TREMOR: Specimen[] = [
  { id: "tremor-spark", name: "Spark Area, Line and Bar chart", group: "tremor", libs: "Tremor", file: "src/components/SparkChart/SparkChart.tsx", install: tremor("src/components/SparkChart/SparkChart.tsx", CH),
    when: "Reach for them for the trend inside a tile, one line of ink with no axes; swap the numbers and the chart redraws.", Stage: SparkStage },
  { id: "tremor-progress-circle", name: "Progress Circle", group: "tremor", libs: "Tremor", file: "src/components/ProgressCircle/ProgressCircle.tsx", install: tremor("src/components/ProgressCircle/ProgressCircle.tsx", CH),
    when: "Reach for it for the one percentage that matters, a ring that fills to the value with the figure inside.", Stage: RingStage },
  { id: "tremor-tracker", name: "Tracker", group: "tremor", libs: "Tremor", file: "src/components/Tracker/Tracker.tsx", install: tremor("src/components/Tracker/Tracker.tsx", CH),
    when: "Reach for it for many small outcomes in a row, one block each, coloured by state; write what the row adds up to beside it.", Stage: TrackerStage, still: "its blocks answer the pointer only, so the meaning is written beside it as text" },
  { id: "tremor-bar-list", name: "Bar List", group: "tremor", libs: "Tremor", file: "src/components/BarList/BarList.tsx", install: tremor("src/components/BarList/BarList.tsx", CH),
    when: "Reach for it for a ranked handful of named quantities, each a bar on one shared scale; with a handler each bar is a key.", Stage: BarListStage },
  { id: "tremor-category-bar", name: "Category Bar", group: "tremor", libs: "Tremor", file: "src/components/CategoryBar/CategoryBar.tsx", install: tremor("src/components/CategoryBar/CategoryBar.tsx", CH),
    when: "Reach for it for one total split into parts, with a marker for where a value sits inside it.", Stage: CategoryStage },
  { id: "tremor-tooltip", name: "Tooltip", group: "tremor", libs: "Tremor", file: "src/components/Tooltip/Tooltip.tsx", install: tremor("src/components/Tooltip/Tooltip.tsx", "tooltip"),
    when: "Reach for it where a Tremor part needs a note on hover, such as a marker or a bar; for the app's own icon keys use the COSS tooltip.", Stage: TooltipStage },
];
