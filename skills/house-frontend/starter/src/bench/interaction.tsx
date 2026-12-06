// Vaul and Sonner: best-in-class gesture physics for drawers and stacked notifications.
import { useState } from "react";
import { Drawer } from "vaul";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { INSTALL } from "./install";
import { Readout, type Specimen } from "./kit";

function DrawerStage() {
  const [snap, setSnap] = useState<number | string | null>(0.5);
  const SNAPS = [0.5, 1];
  return (
    <Drawer.Root snapPoints={SNAPS} activeSnapPoint={snap} setActiveSnapPoint={setSnap} onOpenChange={(o) => o && setSnap(SNAPS[0])}>
      <Drawer.Trigger asChild><Button variant="outline" data-specimen-action>Pull up a drawer</Button></Drawer.Trigger>
      <Drawer.Portal>
        <Drawer.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Drawer.Content className="fixed inset-x-0 bottom-0 z-50 mx-auto flex h-full max-h-[96dvh] w-full max-w-lg flex-col rounded-t-panel border-t border-hairline bg-surface text-ink outline-none">
          <Drawer.Handle className="mt-3 !h-1.5 !w-10 !bg-track" />
          <div className="flex-1 overflow-y-auto p-5">
            <Drawer.Title className="text-title font-medium">Drawer</Drawer.Title>
            <Drawer.Description className="mt-1 text-sm text-ink-2">Drag the handle to the second stop or down to close; tap the handle to cycle the stops.</Drawer.Description>
            <Drawer.Close asChild><Button variant="outline" className="mt-4">Close</Button></Drawer.Close>
          </div>
        </Drawer.Content>
      </Drawer.Portal>
    </Drawer.Root>
  );
}

function ToastStage() {
  const [n, setN] = useState(0);
  return (
    <div className="flex flex-col items-center gap-3">
      <div className="flex gap-2">
        <Button variant="outline" data-specimen-action onClick={() => { setN((x) => x + 1); toast.success(`Toast ${n + 1}`); }}>Fire a toast</Button>
        <Button variant="ghost" onClick={() => toast.dismiss()}>Clear</Button>
      </div>
      <Readout id="value">fired {n}; press a few times to see them stack</Readout>
    </div>
  );
}

export const INTERACTION: Specimen[] = [
  { id: "vaul-drawer", name: "Vaul Drawer", group: "vaul-sonner", libs: "Vaul", file: "node_modules/vaul (the package; no copied file)", install: INSTALL.engines,
    when: "Reach for it for a sheet that rises from the bottom of a phone, follows the finger, rests on snap points and flicks away.", Stage: DrawerStage },
  { id: "sonner-toast", name: "Sonner Toaster", group: "vaul-sonner", libs: "Sonner", file: "node_modules/sonner (the package) and the Toaster in src/App.tsx", install: INSTALL.engines,
    when: "Reach for it to confirm something that finished out of the person's sight; notices stack, fan out on hover and swipe away.", Stage: ToastStage },
];
