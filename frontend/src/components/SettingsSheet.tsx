import { RefreshCw, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { Drawer } from "vaul";
import { Button } from "@/components/ui/button";
import { useMediaQuery } from "@/lib/useMediaQuery";

interface SettingsSheetProps {
  open: boolean;
  onRefresh: () => void;
  onClose: () => void;
}


export function SettingsSheet({ open, onRefresh, onClose }: SettingsSheetProps) {
  const desktop = useMediaQuery("(min-width: 640px)");
  const dialogRef = useRef<HTMLDialogElement | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!desktop || !dialog) return;
    if (open && !dialog.open) {
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [desktop, open]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!desktop || !dialog) return;
    const onCloseEvt = () => onClose();
    dialog.addEventListener("close", onCloseEvt);
    return () => dialog.removeEventListener("close", onCloseEvt);
  }, [desktop, onClose]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!desktop || !dialog || "closedBy" in HTMLDialogElement.prototype) return;
    let pressedOutside = false;
    const outside = (e: PointerEvent) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    const onDown = (e: PointerEvent) => {
      pressedOutside = dialog.open && outside(e);
    };
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && dialog.open && outside(e)) dialog.close();
      pressedOutside = false;
    };
    dialog.addEventListener("pointerdown", onDown);
    dialog.addEventListener("pointerup", onUp);
    return () => {
      dialog.removeEventListener("pointerdown", onDown);
      dialog.removeEventListener("pointerup", onUp);
    };
  }, [desktop, open]);

  const content = (
    <div className="space-y-5 p-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 id="settings-title" className="text-[16px] font-medium tracking-[-0.02em] text-balance text-ink">
            Settings
          </h2>
          <p className="text-[13px] text-ink-2">Connection</p>
        </div>
        <Button variant="ghost" size="icon-sm" aria-label="Close dialog" className="fleet-press" onClick={onClose}>
          <X className="size-4" strokeWidth={1.5} />
        </Button>
      </div>

      <div className="flex items-center justify-between gap-3 border-t border-hairline pt-4">
        <div className="min-w-0">
          <p className="text-[14px] font-medium text-ink">Live updates</p>
          <p className="text-[12px] text-ink-2">Syncs automatically while your team runs</p>
        </div>
        <Button
          variant="outline"
          size="sm"
          className="fleet-press shrink-0"
          onClick={() => {
            onRefresh();
            onClose();
          }}
        >
          <RefreshCw className="size-3.5" strokeWidth={1.5} />
          <span>Refresh now</span>
        </Button>
      </div>
    </div>
  );

  if (desktop) {
    return (
      <dialog
        ref={dialogRef}
        closedby="any"
        aria-labelledby="settings-title"
        className="fleet-lightbox w-[min(380px,calc(100vw-32px))]"
      >
        {content}
      </dialog>
    );
  }

  return (
    <Drawer.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <Drawer.Portal>
        <Drawer.Overlay className="fixed inset-0 z-50 bg-(--backdrop)" />
        <Drawer.Content
          aria-describedby={undefined}
          className="fixed inset-x-0 bottom-0 z-50 rounded-t-panel border-t border-hairline bg-surface text-ink focus-visible:outline-2 focus-visible:outline-ring"
        >
          <Drawer.Title className="sr-only">Settings</Drawer.Title>
          <Drawer.Handle className="mx-auto mt-2.5 !h-1 !w-9 !bg-track" />
          <div className="pb-4">{content}</div>
        </Drawer.Content>
      </Drawer.Portal>
    </Drawer.Root>
  );
}
