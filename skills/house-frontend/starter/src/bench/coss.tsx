// COSS UI (formerly Origin UI): surgical, compact inputs, buttons and hairline-border primitives.
import { useState } from "react";
import { Info, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { InputGroup, InputGroupAddon, InputGroupInput, InputGroupTextarea } from "@/components/ui/input-group";
import { Kbd } from "@/components/ui/kbd";
import { Tabs, TabsList, TabsPanel, TabsTab } from "@/components/ui/tabs";
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control";
import { Badge } from "@/components/ui/badge";
import { Avatar, AvatarFallback, AvatarGroup, AvatarGroupCount } from "@/components/ui/avatar";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tooltip, TooltipPopup, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { INSTALL } from "./install";
import { Readout, type Specimen } from "./kit";

function ButtonStage() {
  const [n, setN] = useState(0);
  const [busy, setBusy] = useState(false);
  const press = () => { setBusy(true); setN((x) => x + 1); setTimeout(() => setBusy(false), 600); };
  return (
    <div className="flex flex-col items-center gap-3">
      <div className="flex flex-wrap justify-center gap-2">
        <Button data-specimen-action loading={busy} onClick={press}>Press</Button>
        <Button variant="outline">Outline</Button>
        <Button variant="secondary">Secondary</Button>
        <Button variant="ghost">Ghost</Button>
        <Button variant="destructive-outline">Destructive</Button>
        <Button variant="link">Link</Button>
      </div>
      <div className="flex items-center gap-2"><Button size="sm" variant="outline">Small</Button><Button size="xs" variant="outline">Extra small</Button><Spinner className="size-4 text-icon" /></div>
      <Readout id="value">pressed {n} {n === 1 ? "time" : "times"}</Readout>
    </div>
  );
}

const WORDS = ["Alpha", "Beta", "Gamma"];
function InputStage() {
  const [q, setQ] = useState("");
  const shown = WORDS.filter((w) => w.toLowerCase().includes(q.trim().toLowerCase()));
  return (
    <div className="flex w-full max-w-sm flex-col gap-3">
      <InputGroup>
        <InputGroupAddon><Search className="size-4 text-icon" strokeWidth={1.5} aria-hidden /></InputGroupAddon>
        <InputGroupInput type="search" data-specimen-action aria-label="Search the words" placeholder="Search the words" value={q} onChange={(e) => setQ(e.target.value)} />
        <InputGroupAddon align="inline-end"><Kbd>⌘K</Kbd></InputGroupAddon>
      </InputGroup>
      <ul className="flex flex-wrap gap-2" data-words aria-label="Words">
        {shown.map((w) => <li key={w}><Badge variant="outline" size="lg">{w}</Badge></li>)}
      </ul>
      {!shown.length && <p data-search-empty role="status" className="text-sm text-ink-2">No word matches “{q.trim()}”</p>}
      <InputGroup><InputGroupTextarea aria-label="A note" placeholder="A textarea, two lines" rows={2} /></InputGroup>
    </div>
  );
}

function TabsStage() {
  return (
    <div className="flex w-full max-w-sm flex-col gap-4">
      <Tabs defaultValue="one">
        <TabsList variant="underline" aria-label="Underline tabs">
          <TabsTab value="one" data-specimen-action>One <Badge size="sm" variant="secondary">3</Badge></TabsTab>
          <TabsTab value="two">Two <Badge size="sm" variant="secondary">12</Badge></TabsTab>
          <TabsTab value="three">Three</TabsTab>
        </TabsList>
        <TabsPanel value="one" className="pt-2 text-sm text-ink-2">Panel one</TabsPanel>
        <TabsPanel value="two" className="pt-2 text-sm text-ink-2">Panel two</TabsPanel>
        <TabsPanel value="three" className="pt-2 text-sm text-ink-2">Panel three</TabsPanel>
      </Tabs>
      <Tabs defaultValue="a">
        <TabsList aria-label="Default tabs">
          <TabsTab value="a">Day</TabsTab><TabsTab value="b">Week</TabsTab><TabsTab value="c">Month</TabsTab>
        </TabsList>
      </Tabs>
    </div>
  );
}

function SegmentedStage() {
  const [v, setV] = useState("list");
  return (
    <div className="flex flex-col items-center gap-3">
      <SegmentedControl aria-label="View">
        {["list", "grid", "map"].map((id) => (
          <SegmentedControlItem key={id} data-specimen-action data-id={id} aria-pressed={v === id} data-checked={v === id ? "" : undefined} onClick={() => setV(id)}>{id[0].toUpperCase() + id.slice(1)}</SegmentedControlItem>
        ))}
      </SegmentedControl>
      <Readout id="value">view: {v}</Readout>
    </div>
  );
}

function BadgeAvatarStage() {
  return (
    <div className="flex flex-col items-center gap-4">
      <div className="flex flex-wrap justify-center gap-2">
        {(["default", "secondary", "outline", "info", "success", "warning", "error"] as const).map((v) => <Badge key={v} variant={v} size="lg">{v}</Badge>)}
      </div>
      <AvatarGroup>
        {["A", "B", "C"].map((l) => <Avatar key={l}><AvatarFallback>{l}</AvatarFallback></Avatar>)}
        <AvatarGroupCount>+2</AvatarGroupCount>
      </AvatarGroup>
    </div>
  );
}

function TableStage() {
  const [on, setOn] = useState<number | null>(null);
  return (
    <div className="w-full max-w-md">
      <Table>
        <TableHeader><TableRow><TableHead>Name</TableHead><TableHead className="text-right">Value</TableHead></TableRow></TableHeader>
        <TableBody>
          {[1, 2, 3].map((r) => (
            <TableRow key={r} data-state={on === r ? "selected" : undefined} className={cn(on === r && "bg-board")}>
              <TableCell><button type="button" data-specimen-action aria-pressed={on === r} onClick={() => setOn(on === r ? null : r)} className="-mx-1.5 cursor-pointer rounded-md px-1.5 py-1 text-left outline-none hover:bg-track focus-visible:ring-2 focus-visible:ring-blue">Row {r}</button></TableCell>
              <TableCell className="text-right font-mono tabular-nums">{r * 12}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function TooltipStage() {
  return (
    <Tooltip>
      <TooltipTrigger render={<Button variant="outline" size="icon-lg" aria-label="What this key does" data-specimen-action />}><Info className="size-4" strokeWidth={1.5} /></TooltipTrigger>
      <TooltipPopup>A tooltip names an icon-only key</TooltipPopup>
    </Tooltip>
  );
}

export const COSS: Specimen[] = [
  { id: "coss-button", name: "Button, Spinner", group: "coss", libs: "COSS UI", file: "src/components/ui/button.tsx, src/components/ui/spinner.tsx", install: INSTALL.cossButton,
    when: "Reach for it for every ordinary action: default blue to confirm, outline for normal actions, ghost for low emphasis, with a loading state that keeps its width.", Stage: ButtonStage },
  { id: "coss-input-group", name: "Input Group, Kbd, Textarea", group: "coss", libs: "COSS UI", file: "src/components/ui/input-group.tsx, input.tsx, textarea.tsx, kbd.tsx", install: INSTALL.coss,
    when: "Reach for it for a compact field with an icon and a keyboard hint inside one hairline border; type to filter the words.", Stage: InputStage },
  { id: "coss-tabs", name: "Tabs, Badge count chips", group: "coss", libs: "COSS UI", file: "src/components/ui/tabs.tsx", install: INSTALL.coss,
    when: "Reach for it for filters of one list that the person flips between, with the active tab underlined and a count chip where the number means something.", Stage: TabsStage },
  { id: "coss-segmented-control", name: "Segmented Control", group: "coss", libs: "COSS UI", file: "src/components/ui/segmented-control.tsx", install: INSTALL.coss,
    when: "Reach for it for a switch between two to four views of the same thing; its raised indicator moves with a 200 ms CSS transition.", Stage: SegmentedStage },
  { id: "coss-badge-avatar", name: "Badge, Avatar, Avatar Group", group: "coss", libs: "COSS UI", file: "src/components/ui/badge.tsx, src/components/ui/avatar.tsx", install: INSTALL.coss,
    when: "Reach for them for a state word on a hairline pill and for who-is-on-it faces, with fallback initials when there is no picture.", Stage: BadgeAvatarStage, still: "a label and a face have nothing to press" },
  { id: "coss-table", name: "Table", group: "coss", libs: "COSS UI", file: "src/components/ui/table.tsx", install: INSTALL.coss,
    when: "Reach for it when comparison is the job: a tinted header band, hairline rows, figures in mono, one tab stop per row.", Stage: TableStage },
  { id: "coss-tooltip", name: "Tooltip", group: "coss", libs: "COSS UI", file: "src/components/ui/tooltip.tsx", install: INSTALL.coss,
    when: "Reach for it to name an icon-only key, on hover and on keyboard focus.", Stage: TooltipStage },
];
