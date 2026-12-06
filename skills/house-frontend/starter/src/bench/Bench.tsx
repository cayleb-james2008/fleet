// The bench: one page of labelled specimens. It is a workbench for choosing parts, not an app shell, not a layout to
// copy and not a product. Each specimen is one installed part at work with the smallest neutral content that makes it
// move; the label strip says its name, library, file, install line and when to reach for it.
import { Moon, Sun } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipPopup, TooltipTrigger } from "@/components/ui/tooltip";
import { useTheme } from "@/chrome/theme";
import { cn } from "@/lib/utils";
import { GROUPS, SPECIMENS } from "./registry";
import type { Specimen } from "./kit";

function ThemeKey() {
  const { theme, toggle } = useTheme();
  return (
    <Tooltip>
      <TooltipTrigger render={<Button variant="outline" size="icon-lg" aria-label={theme === "dark" ? "Switch to light" : "Switch to dark"} onClick={toggle} />}>
        {theme === "dark" ? <Sun className="size-4" strokeWidth={1.5} /> : <Moon className="size-4" strokeWidth={1.5} />}
      </TooltipTrigger>
      <TooltipPopup>{theme === "dark" ? "Light mode" : "Dark mode"}</TooltipPopup>
    </Tooltip>
  );
}

function Label({ children }: { children: string }) {
  return <dt className="text-xs font-medium uppercase tracking-label text-ink-2">{children}</dt>;
}

function Card({ s }: { s: Specimen }) {
  const { Stage } = s;
  return (
    <section
      id={s.id}
      data-specimen={s.id}
      {...(s.still ? { "data-specimen-still": s.still } : {})}
      aria-labelledby={`${s.id}-name`}
      className={cn("flex min-w-0 scroll-mt-6 flex-col rounded-2xl border border-hairline bg-surface", s.wide && "lg:col-span-2")}
    >
      <div className="flex flex-col gap-1 p-4 pb-3">
        <h3 id={`${s.id}-name`} className="text-ui font-medium">{s.name}</h3>
        <p className="text-sm text-ink-2">{s.when}</p>
      </div>
      <div className="flex flex-1 px-4">
        <div data-stage className="flex min-h-32 min-w-0 flex-1 items-center justify-center rounded-xl bg-board p-4">
          <Stage />
        </div>
      </div>
      <dl className="mt-3 grid gap-2 border-t border-hairline p-4 text-xs">
        <div><Label>Library</Label><dd className="mt-0.5 text-sm">{s.libs}</dd></div>
        <div><Label>File</Label><dd className="mt-0.5 font-mono [overflow-wrap:anywhere]"><code>{s.file}</code></dd></div>
        <div>
          <Label>Install</Label>
          <dd className="mt-0.5 flex flex-col gap-1">
            {s.install.map((line) => <code key={line} className="block whitespace-pre-wrap font-mono text-ink-2 [overflow-wrap:anywhere]">{line}</code>)}
          </dd>
        </div>
      </dl>
    </section>
  );
}

export function Bench() {
  return (
    <div className="min-h-dvh bg-canvas">
      <div className="mx-auto max-w-[1320px] px-4 pb-24 pt-8 sm:px-8 sm:pt-12">
        <header className="flex flex-col gap-3">
          <div className="flex items-center justify-between gap-3">
            <p className="text-xs font-medium uppercase tracking-label text-ink-2">House bench</p>
            <ThemeKey />
          </div>
          <h1 className="text-[28px] font-medium leading-9 tracking-tight">Bench of parts</h1>
          <p className="max-w-[68ch] text-ui text-ink-2">
            This is a bench of parts, not a layout to copy. Each card is one installed part at work, with the smallest neutral content that makes it move, so you can see it and try it before you compose with it. Nothing here is a screen, a template or a product: choose parts by role, then arrange them for your own product from its own job (<code className="font-mono text-sm">references/composing.md</code>).
          </p>
          <nav aria-label="Libraries" className="mt-1 flex flex-wrap gap-2">
            {GROUPS.map((g) => (
              <a key={g.key} href={`#group-${g.key}`} className="inline-flex h-9 items-center rounded-full border border-hairline bg-surface px-3 text-sm text-ink-2 outline-none hover:text-ink focus-visible:ring-2 focus-visible:ring-blue">{g.title}</a>
            ))}
          </nav>
        </header>

        {GROUPS.map((g) => {
          const list = SPECIMENS.filter((s) => s.group === g.key);
          return (
            <section key={g.key} id={`group-${g.key}`} aria-labelledby={`h-${g.key}`} className="mt-12 scroll-mt-6">
              <div className="mb-4 flex flex-col gap-1">
                <h2 id={`h-${g.key}`} className="text-title font-medium">{g.title} <span className="text-sm font-normal text-ink-2">· {g.kind}</span></h2>
                <p className="max-w-[72ch] text-ui text-ink-2">{["deps", "together", "house"].includes(g.key) ? "" : "For: "}{g.role}</p>
                {g.key === "house" && <p className="text-sm text-ink-2">The FocusSheet is shown under Together, because it is a pairing.</p>}
              </div>
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                {list.map((s) => <Card key={s.id} s={s} />)}
              </div>
            </section>
          );
        })}
      </div>
    </div>
  );
}
