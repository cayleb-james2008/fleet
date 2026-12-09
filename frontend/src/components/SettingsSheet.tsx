import { Monitor, Moon, RefreshCw, Sun, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { Drawer } from "vaul";
import { AnimatedBackground } from "@/components/ui/animated-background";
import { Button } from "@/components/ui/button";
import { useMediaQuery } from "@/lib/useMediaQuery";
import * as preset from "@/motion";
import type { ThemePreference } from "@/types";

interface SettingsSheetProps {
  open: boolean;
  preference: ThemePreference;
  onSelectTheme: (pref: ThemePreference) => void;
  onRefresh: () => void;
  onClose: () => void;
}

const THEME_OPTIONS: Array<{ id: ThemePreference; label: string; Icon: typeof Sun }> = [
  { id: "light", label: "Light", Icon: Sun },
  { id: "dark", label: "Dark", Icon: Moon },
  { id: "system", label: "System", Icon: Monitor },
];

export function SettingsSheet({ open, preference, onSelectTheme, onRefresh, onClose }: SettingsSheetProps) {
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
          <p className="text-[13px] text-ink-2">Appearance and connection</p>
        </div>
        <Button variant="ghost" size="icon-sm" aria-label="Close dialog" className="fleet-press" onClick={onClose}>
          <X className="size-4" strokeWidth={1.5} />
        </Button>
      </div>

      <div className="space-y-2">
        <span className="block text-[13px] font-medium text-ink">Appearance</span>
        <div
          role="radiogroup"
          aria-label="Theme preference"
          className="grid grid-cols-3 rounded-lg border border-hairline bg-track p-1"
        >
          <AnimatedBackground
            defaultValue={preference}
            onValueChange={(next) => {
              if (next === "light" || next === "dark" || next === "system") {
                onSelectTheme(next);
              }
            }}
            transition={preset.glide}
            className="rounded-md bg-raised shadow-raised"
          >
            {THEME_OPTIONS.map(({ id, label, Icon }) => {
              const checked = preference === id;
              return (
                <button
                  key={id}
                  type="button"
                  role="radio"
                  aria-checked={checked}
                  data-id={id}
                  className="fleet-tr flex h-8 w-full cursor-pointer items-center justify-center gap-1.5 rounded-md px-2 text-[13px] font-medium text-ink focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring"
                >
                  <Icon className="size-3.5 shrink-0 text-icon" strokeWidth={1.5} />
                  <span>{label}</span>
                </button>
              );
            })}
          </AnimatedBackground>
        </div>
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
