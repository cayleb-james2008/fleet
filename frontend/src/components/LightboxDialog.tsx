import { ExternalLink, SkipBack, SkipForward, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { FrameImage } from "@/components/FrameImage";
import { RankAvatar } from "@/components/RankAvatar";
import { Button } from "@/components/ui/button";
import { formatRelativeTime, maskHome } from "@/lib/humanize";
import { openFileInAuxPane } from "@/sidecar";
import type { BoardMessage, FrameAsset } from "@/types";

let displayTransitionSupported: boolean | undefined;
function canTransitionDisplay(): boolean {
  if (displayTransitionSupported !== undefined) return displayTransitionSupported;
  if (typeof window === "undefined" || !window.CSS?.supports?.("transition-behavior", "allow-discrete") || !document.body) {
    return false;
  }
  const probe = document.createElement("div");
  probe.style.cssText = "transition: display 1s allow-discrete !important; display: block;";
  document.body.appendChild(probe);
  getComputedStyle(probe).display;
  probe.style.display = "none";
  displayTransitionSupported = getComputedStyle(probe).display === "block";
  probe.remove();
  return displayTransitionSupported;
}

function supportsTopLayerExit(): boolean {
  return typeof window !== "undefined" && Boolean(window.CSS?.supports?.("overlay", "auto")) && canTransitionDisplay();
}

async function closeTopLayer(dialog: HTMLDialogElement) {
  if (!supportsTopLayerExit()) {
    dialog.setAttribute("data-closing", "");
    const animations = dialog.getAnimations({ subtree: true });
    if (animations.length > 0) {
      await Promise.race([
        Promise.allSettled(animations.map((a) => a.finished)),
        new Promise((r) => setTimeout(r, 400)),
      ]);
    }
    if (!dialog.hasAttribute("data-closing")) return;
    dialog.removeAttribute("data-closing");
  }
  if (dialog.open) dialog.close();
}

interface LightboxDialogProps {
  swarmId: string;
  frames: FrameAsset[];
  messages: BoardMessage[];
  activeIndex: number | null;
  onStep: (nextIndex: number) => void;
  onClose: () => void;
}

export function LightboxDialog({ swarmId, frames, messages, activeIndex, onStep, onClose }: LightboxDialogProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const [zoomed, setZoomed] = useState(false);

  const validIdx =
    activeIndex !== null && frames.length > 0
      ? Math.min(frames.length - 1, Math.max(0, activeIndex))
      : null;
  const frame = validIdx !== null ? frames[validIdx] : undefined;

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (validIdx !== null && !dialog.open) {
      setZoomed(false);
      dialog.showModal();
    } else if (validIdx === null && dialog.open) {
      closeTopLayer(dialog);
    }
  }, [validIdx]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    const handleCancel = (e: Event) => {
      e.preventDefault();
      closeTopLayer(dialog);
    };
    const handleClose = () => {
      dialog.removeAttribute("data-closing");
      onClose();
    };
    dialog.addEventListener("cancel", handleCancel);
    dialog.addEventListener("close", handleClose);
    return () => {
      dialog.removeEventListener("cancel", handleCancel);
      dialog.removeEventListener("close", handleClose);
    };
  }, [onClose]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog || "closedBy" in HTMLDialogElement.prototype) return;
    let pressedOutside = false;
    const outside = (e: PointerEvent) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    const onDown = (e: PointerEvent) => {
      pressedOutside = dialog.open && outside(e);
    };
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && dialog.open && outside(e)) closeTopLayer(dialog);
      pressedOutside = false;
    };
    dialog.addEventListener("pointerdown", onDown);
    dialog.addEventListener("pointerup", onUp);
    return () => {
      dialog.removeEventListener("pointerdown", onDown);
      dialog.removeEventListener("pointerup", onUp);
    };
  }, []);

  const requestClose = useCallback(() => {
    if (dialogRef.current) closeTopLayer(dialogRef.current);
  }, []);

  const timestamp = (() => {
    if (!frame) return "";
    if (frame.seq > 0) {
      const matched = messages.find((m) => m.seq === frame.seq);
      if (matched?.ts) return formatRelativeTime(matched.ts);
      if (matched?.time) return matched.time;
    }
    return frame.mtimeMs ? formatRelativeTime(frame.mtimeMs) : "";
  })();

  const caption = frame ? maskHome(frame.caption || frame.path.split("/").pop() || "Screenshot") : "";

  return (
    <dialog
      ref={dialogRef}
      closedby="any"
      aria-labelledby="lightbox-title"
      data-testid="progress-lightbox"
      className="fleet-lightbox w-[min(94vw,920px)] overflow-hidden"
    >
      {frame && validIdx !== null && (
        <div className="flex max-h-[90dvh] flex-col">
          <div className="flex items-center justify-between gap-3 border-b border-hairline bg-surface px-4 py-3">
            <div className="flex min-w-0 items-center gap-2">
              {frame.agent && <RankAvatar name={frame.agent} size={22} />}
              <h1 id="lightbox-title" className="truncate text-[14px] font-medium tracking-[-0.02em] text-ink">
                {frame.agent || "Preview"}
              </h1>
              <span className="text-[12px] text-ink-3 tabular-nums">
                <span className="font-mono tabular-nums">{validIdx + 1}</span> of{" "}
                <span className="font-mono tabular-nums">{frames.length}</span>
              </span>
              {timestamp && (
                <span className="font-mono text-[12px] text-ink-2 tabular-nums">{timestamp}</span>
              )}
            </div>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="Close progress viewer"
              className="fleet-press shrink-0"
              onClick={requestClose}
            >
              <X className="size-4" strokeWidth={1.5} />
            </Button>
          </div>

          <div className="flex min-h-0 flex-1 items-center justify-center overflow-auto bg-board p-3">
            <FrameImage
              swarmId={swarmId}
              path={frame.path}
              version={frame.mtimeMs || frame.seq}
              alt={caption}
              priority="high"
              actionLabel={zoomed ? `Zoom out: ${caption}` : `Zoom in: ${caption}`}
              onClick={() => setZoomed((z) => !z)}
              className="rounded-card border border-hairline"
              imgClassName={
                zoomed
                  ? "max-h-none max-w-none rounded-card object-contain"
                  : "max-h-[64vh] max-w-full rounded-card object-contain"
              }
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-hairline bg-surface px-4 py-2.5">
            <p className="min-w-0 flex-1 truncate text-[13px] font-medium text-ink">{caption}</p>
            <div className="flex shrink-0 items-center gap-1.5">
              {frames.length >= 2 && (
                <>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={validIdx <= 0}
                    className="fleet-press"
                    onClick={() => {
                      setZoomed(false);
                      onStep(validIdx - 1);
                    }}
                  >
                    <SkipBack className="size-3.5" strokeWidth={1.5} />
                    <span>Prev</span>
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={validIdx >= frames.length - 1}
                    className="fleet-press"
                    onClick={() => {
                      setZoomed(false);
                      onStep(validIdx + 1);
                    }}
                  >
                    <span>Next</span>
                    <SkipForward className="size-3.5" strokeWidth={1.5} />
                  </Button>
                </>
              )}
              {typeof window !== "undefined" && typeof window.sidecar?.ui?.toggleAuxPane === "function" && (
                <Button
                  variant="outline"
                  size="sm"
                  className="fleet-press"
                  onClick={() => openFileInAuxPane(frame.path)}
                >
                  <ExternalLink className="size-3.5" strokeWidth={1.5} />
                  <span>Open file</span>
                </Button>
              )}
            </div>
          </div>
        </div>
      )}
    </dialog>
  );
}
