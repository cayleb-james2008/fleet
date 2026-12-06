// Parts the Kibo CLI pulled in from the shadcn default registry. They are installed, so they are on the bench.
import { useState } from "react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { ContextMenu, ContextMenuContent, ContextMenuItem, ContextMenuTrigger } from "@/components/ui/context-menu";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Button } from "@/components/ui/button";
import { INSTALL } from "./install";
import { Readout, type Specimen } from "./kit";

const FILE = (n: string) => `src/components/ui/${n}.tsx`;

function CardStage() {
  return (
    <Card className="w-60"><CardHeader className="p-4 pb-2"><CardTitle className="text-ui font-medium">Card</CardTitle><CardDescription className="text-sm">A white surface with a hairline</CardDescription></CardHeader><CardContent className="p-4 pt-0 font-mono text-sm">12 34 56</CardContent></Card>
  );
}
function ScrollStage() {
  return (
    <ScrollArea className="h-24 w-56 rounded-xl border border-hairline bg-surface">
      <ul className="p-3 font-mono text-sm">{Array.from({ length: 12 }, (_, i) => <li key={i} className="py-0.5">Line {i + 1}</li>)}</ul>
    </ScrollArea>
  );
}
function PopoverStage() {
  return (
    <Popover>
      <PopoverTrigger asChild><Button variant="outline" data-specimen-action>Open a popover</Button></PopoverTrigger>
      <PopoverContent className="text-sm" data-popover>A small floating panel. Escape closes it.</PopoverContent>
    </Popover>
  );
}
function DialogStage() {
  return (
    <Dialog>
      <DialogTrigger asChild><Button variant="outline" data-specimen-action>Open a dialog</Button></DialogTrigger>
      <DialogContent>
        <DialogHeader><DialogTitle>Dialog</DialogTitle><DialogDescription>A plain modal for a confirm or a short form, when nothing grew into it.</DialogDescription></DialogHeader>
        <DialogFooter><DialogClose asChild><Button variant="outline">Close</Button></DialogClose></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
function MenuStage() {
  const [chose, setChose] = useState("nothing");
  return (
    <div className="flex w-full max-w-xs flex-col items-center gap-3">
      <ContextMenu>
        <ContextMenuTrigger asChild>
          <div tabIndex={0} role="group" aria-label="Context menu area" data-specimen-action className="flex h-20 w-full items-center justify-center rounded-xl border border-dashed border-hairline px-3 text-center text-sm text-ink-2 outline-none focus-visible:ring-2 focus-visible:ring-blue">Right-click here, or focus it and press Shift+F10</div>
        </ContextMenuTrigger>
        <ContextMenuContent><ContextMenuItem onSelect={() => setChose("Item one")}>Item one</ContextMenuItem><ContextMenuItem onSelect={() => setChose("Item two")}>Item two</ContextMenuItem></ContextMenuContent>
      </ContextMenu>
      <Readout id="value">chose: {chose}</Readout>
    </div>
  );
}
function CommandStage() {
  return (
    <Command className="w-full max-w-xs rounded-xl border border-hairline bg-surface">
      <CommandInput data-specimen-action aria-label="Filter the commands" placeholder="Filter the commands" />
      <CommandList><CommandEmpty>No command matches</CommandEmpty><CommandGroup>{["Alpha", "Beta", "Gamma"].map((w) => <CommandItem key={w} value={w}>{w}</CommandItem>)}</CommandGroup></CommandList>
    </Command>
  );
}

const DEP = (id: string, name: string, file: string, when: string, Stage: Specimen["Stage"], extra: Partial<Specimen> = {}): Specimen => ({
  id, name, group: "deps", libs: "shadcn default registry, pulled in by Kibo UI", file: FILE(file), install: id === "dep-card" || id === "dep-scroll-area" ? INSTALL.kiboKanban : INSTALL.kiboGantt, when, Stage, ...extra,
});
export const DEPS: Specimen[] = [
  DEP("dep-card", "Card", "card", "Reach for it as the plain white surface a Kibo widget sits on, when no tinted card of the house is needed.", CardStage, { still: "a surface has nothing to press" }),
  DEP("dep-scroll-area", "Scroll Area", "scroll-area", "Reach for it for a column or panel that scrolls on its own with a quiet bar; give it a focusable child if it holds controls.", ScrollStage, { still: "it scrolls by wheel and touch; keyboard scrolling needs a focusable child" }),
  DEP("dep-popover", "Popover", "popover", "Reach for it for a small panel anchored to a key, closed by Escape or a click away.", PopoverStage),
  DEP("dep-dialog", "Dialog", "dialog", "Reach for it for a confirm or a short form when nothing grew into it; use the morphing dialog when it opens from a card.", DialogStage),
  DEP("dep-context-menu", "Context Menu", "context-menu", "Reach for it for actions on a thing that the person asks for with a right-click, long press or Shift+F10.", MenuStage),
  DEP("dep-command", "Command", "command", "Reach for it for a filter-as-you-type list of commands; the house Island opens its search over the same cmdk idea.", CommandStage),
];
