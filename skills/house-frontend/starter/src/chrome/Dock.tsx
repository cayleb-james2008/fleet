// Move 1: the dock. Floating, bottom centre on a desktop, a bar across the bottom on a phone. Keys are real buttons
// (Motion Primitives dock part, edited), the highlight glides on a shared layout (Motion layoutId), and the one
// primary action (Cult UI texture button) sits at the end, set apart by a hairline.
import { LayoutGroup, motion } from "motion/react";
import { useId } from "react";
import type { LucideIcon } from "lucide-react";
import { Dock, DockIcon, DockItem, DockLabel } from "@/components/ui/dock";
import { TextureButton } from "@/components/ui/texture-button";
import { glide } from "@/motion";

export type DockKey = { id: string; label: string; Icon: LucideIcon; hint: string };
export type DockAction = { label: string; Icon: LucideIcon; onClick: () => void };

export function HouseDock({ keys, active, onSelect, action, inline = false }: { keys: DockKey[]; active: string; onSelect: (id: string) => void; action: DockAction; /** Sits in the flow of its parent instead of fixed to the window (the bench uses this). */ inline?: boolean }) {
  const group = useId();
  const { Icon: ActionIcon } = action;
  return (
    <nav aria-label="Primary" data-dock className={inline ? "w-full" : "pointer-events-none fixed inset-x-0 bottom-0 z-40 sm:bottom-4"}>
      <div className={`pointer-events-auto mx-auto flex w-full items-center gap-1 bg-surface shadow-lift ${inline ? "rounded-2xl border border-hairline p-1.5" : "border-t border-hairline px-2 pb-[max(0.5rem,env(safe-area-inset-bottom))] pt-1.5 sm:w-fit sm:rounded-2xl sm:border sm:p-1.5"}`}>
        <LayoutGroup id={group}>
          <Dock className="w-full flex-1 justify-between gap-0.5 sm:w-fit sm:flex-none sm:gap-1">
            {keys.map(({ id, label, Icon, hint }) => {
              const on = id === active;
              return (
                <DockItem
                  key={id}
                  data-dock-key={id}
                  aria-current={on ? "true" : undefined}
                  onClick={() => onSelect(id)}
                  className="group min-h-12 min-w-12 flex-1 cursor-pointer flex-col gap-0.5 rounded-xl px-1 text-ink-2 outline-none transition duration-(--dur-press) ease-(--ease-house) hover:text-ink focus-visible:ring-2 focus-visible:ring-blue aria-[current=true]:text-ink motion-safe:active:translate-y-px motion-safe:active:scale-[0.97] sm:min-h-11 sm:flex-none sm:flex-row sm:gap-2 sm:px-3.5"
                >
                  {on && (
                    <motion.span
                      layoutId="dock-highlight"
                      data-dock-highlight
                      aria-hidden
                      className="absolute inset-0 rounded-xl bg-track shadow-raised"
                      transition={glide}
                    />
                  )}
                  <DockIcon className="relative"><Icon className="size-5" strokeWidth={1.5} aria-hidden /></DockIcon>
                  <span className="relative text-xs font-medium sm:text-sm">{label}</span>
                  <DockLabel className="hidden sm:block">{hint}</DockLabel>
                </DockItem>
              );
            })}
          </Dock>
        </LayoutGroup>
        <span aria-hidden className="mx-0.5 h-7 w-px shrink-0 bg-hairline" />
        <TextureButton
          variant="primary"
          onClick={action.onClick}
          aria-label={action.label}
          data-dock-action
          className="min-h-11 w-auto shrink-0 motion-safe:active:translate-y-px motion-safe:active:scale-[0.97]"
        >
          <ActionIcon className="size-4" strokeWidth={1.5} aria-hidden />
          <span className="hidden font-medium sm:inline">{action.label}</span>
        </TextureButton>
      </div>
    </nav>
  );
}
