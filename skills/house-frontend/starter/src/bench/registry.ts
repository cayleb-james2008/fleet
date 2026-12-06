import type { GroupKey, Specimen } from "./kit";
import { MP } from "./mp";
import { MP_ALIVE } from "./mp-alive";
import { COSS } from "./coss";
import { CULT } from "./cult";
import { KIBO } from "./kibo";
import { TREMOR } from "./tremor";
import { INTERACTION } from "./interaction";
import { MOTION } from "./motion";
import { HOUSE } from "./house";
import { TOGETHER } from "./together";
import { DEPS } from "./deps";

export const SPECIMENS: Specimen[] = [...MP, ...MP_ALIVE, ...COSS, ...CULT, ...KIBO, ...TREMOR, ...INTERACTION, ...MOTION, ...HOUSE, ...TOGETHER, ...DEPS];

/** The role of each library in the owner's and Gemini's words (SKILL.md carries the same table). */
export const GROUPS: { key: GroupKey; title: string; kind: string; role: string }[] = [
  { key: "motion-primitives", title: "Motion Primitives", kind: "component registry", role: "restrained, tactile micro-interactions and shared layout transitions" },
  { key: "coss", title: "COSS UI, formerly Origin UI", kind: "component catalogue", role: "surgical, compact inputs, buttons and hairline-border primitives" },
  { key: "cult", title: "Cult UI", kind: "component registry", role: "design-engineer blocks, spring physics and dynamic morphing cards" },
  { key: "kibo", title: "Kibo UI", kind: "application blocks", role: "complex functional widgets (kanban, gantt, calendars, pill groups)" },
  { key: "tremor", title: "Tremor", kind: "data and dashboards", role: "crisp, minimalist charts, sparklines and dense analytics cards" },
  { key: "vaul-sonner", title: "Vaul and Sonner", kind: "interaction primitives", role: "best-in-class gesture physics for drawers and stacked notifications" },
  { key: "motion", title: "Motion (motion.dev)", kind: "animation engine", role: "interruptible springs, layoutId gliding hovers and FLIP layout math" },
  { key: "house", title: "House pieces", kind: "src/chrome and src/parts.tsx, built on the parts above", role: "Optional: many products will not need a dock, an island or an instrument tile" },
  { key: "together", title: "Together", kind: "pairings", role: "Two libraries doing one job, and nothing more than that" },
  { key: "deps", title: "Taken in as dependencies", kind: "shadcn default registry, pulled in by the Kibo CLI", role: "Installed with Kibo UI; not one of the named libraries" },
];
