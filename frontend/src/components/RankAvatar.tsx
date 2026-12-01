import { cn } from "../ui";

export type AgentRank = "commander" | "knight" | "sentinel" | "scout" | "tactician";

export const RANK_ORDER: AgentRank[] = ["commander", "sentinel", "knight", "scout", "tactician"];

export const RANK_META: Record<AgentRank, { label: string; plural: string; tone: "violet" | "info" | "neutral" | "success" | "warning" }> = {
  commander: { label: "Commander", plural: "Commanders", tone: "warning" },
  sentinel: { label: "Sentinel", plural: "Sentinels", tone: "info" },
  knight: { label: "Knight", plural: "Knights", tone: "neutral" },
  scout: { label: "Scout", plural: "Scouts", tone: "success" },
  tactician: { label: "Tactician", plural: "Tacticians", tone: "violet" },
};

export function inferRank(name: string, role?: string): AgentRank {
  const combined = `${role || ""} ${name || ""}`.toLowerCase();
  if (/(?:commander|coordinator|coord|director|lead|architect|captain|chief)/.test(combined)) {
    return "commander";
  }
  if (/(?:sentinel|verif|audit|security|guard|grader|reviewer|tester)/.test(combined)) {
    return "sentinel";
  }
  if (/(?:tactician|harness|radar|rsi|planner|strateg|scholar|analyst)/.test(combined)) {
    return "tactician";
  }
  if (/(?:scout|monitor|narrator|research|explor|watch|recon)/.test(combined)) {
    return "scout";
  }
  return "knight";
}

// Deterministic heraldic armor / cloak palette (high-clarity hues across light and dark backgrounds).
const HERALDIC_COLORS = [
  "#4f46e5", // Royal Indigo
  "#0284c7", // Cobalt Azure
  "#0d9488", // Sea Teal
  "#16a34a", // Emerald Guard
  "#d97706", // Heraldic Amber
  "#dc2626", // Crimson Banner
  "#7c3aed", // Amethyst Guild
  "#db2777", // Rose Crest
  "#2563eb", // Sapphire Steel
  "#65a30d", // Ranger Moss
];

function heraldicHue(name: string): string {
  const clean = String(name || "unit");
  let hash = 0;
  for (let i = 0; i < clean.length; i++) {
    hash = (hash * 31 + clean.charCodeAt(i)) >>> 0;
  }
  return HERALDIC_COLORS[hash % HERALDIC_COLORS.length];
}

function shadeHex(hex: string, factor: number): string {
  const v = parseInt(hex.slice(1), 16);
  const ch = (shift: number) =>
    Math.min(255, Math.max(0, Math.round(((v >> shift) & 255) * factor)))
      .toString(16)
      .padStart(2, "0");
  return `#${ch(16)}${ch(8)}${ch(0)}`;
}

// 14x14 crisp-edge pixel matrices for the 5 soldier/royal ranks:
// c = heraldic armor/cloak, d = dark trim/shadow, a = bright crest/plume/gem,
// g = royal gold, G = deep gold, s = steel, m = dark steel,
// f = face, e = eyes, r = parchment/scroll, p = ranger feather, k = boot/belt
const SPRITE_ROWS: Record<AgentRank, string[]> = {
  commander: [
    "...g..g..g....",
    "...ggggggg....",
    "...GGGGGGG....",
    "...dfffffd....",
    "...dfefefd....",
    "..ccccccccc...",
    ".dcccccccccdd.",
    ".dcggccggcccd.",
    ".dccccccccccd.",
    "..dccccccccd..",
    "...cccccccc...",
    "...cckcckcc...",
    "...kkk..kkk...",
    "..............",
  ],
  knight: [
    ".....aaaa.....",
    "....aaasss....",
    "...ssssssss...",
    "...smmmmmms...",
    "...sfefefms...",
    "...smmmmmms...",
    "..ssccccccss..",
    ".dccccccccccd.",
    ".dcccsssscccd.",
    "..dccccccccd..",
    "...cccccccc...",
    "...cckcckcc...",
    "...mmm..mmm...",
    "..............",
  ],
  sentinel: [
    ".....aaaa.....",
    "....ssssss....",
    "...ssmmmmss...",
    "...smffffms...",
    "...smfefems...",
    "...ssssssss...",
    ".hhccccccccc..",
    "haahccccccccd.",
    "hhchccccccccd.",
    "hhhhccccccccd.",
    ".hh.cccccccc..",
    "....cckcckcc..",
    "....mmm..mmm..",
    "..............",
  ],
  scout: [
    "....dddddd....",
    "...dddddddd.p.",
    "..dddccccddpp.",
    "..ddffffffdd..",
    "..ddfeffefdd..",
    "..ddccccccdd..",
    ".dccccccccccd.",
    ".dcccddddcccd.",
    "..dccccccccd..",
    "...cccccccc...",
    "...cckcckcc...",
    "...kkk..kkk...",
    "..............",
    "..............",
  ],
  tactician: [
    "....ssssss....",
    "...sssaasss...",
    "...sffffffs...",
    "...sfefeffs...",
    "..dccccccccd..",
    ".dcccccccccrr.",
    ".dccccccccrwrr",
    ".dccccccccrrwr",
    "..dccccccccrr.",
    "...cccccccc...",
    "...cckcckcc...",
    "...kkk..kkk...",
    "..............",
    "..............",
  ],
};

export function RankAvatar({
  name,
  role,
  rank: explicitRank,
  size = 28,
  className,
}: {
  name: string;
  role?: string;
  rank?: AgentRank;
  size?: number;
  className?: string;
}) {
  const rank = explicitRank || inferRank(name, role);
  const cloak = heraldicHue(name);
  const trim = shadeHex(cloak, 0.52);
  const crest = rank === "commander" ? "#fbbf24" : shadeHex(cloak, 1.35);
  const palette: Record<string, string> = {
    c: cloak,
    d: trim,
    a: crest,
    g: "#fbbf24",
    G: "#b45309",
    s: "#cbd5e1",
    m: "#64748b",
    f: "#f6d7bd",
    e: "#16131c",
    r: "#fef3c7",
    w: "#d97706",
    p: "#34d399",
    h: "#94a3b8",
    k: "#334155",
  };
  const rows = SPRITE_ROWS[rank];
  const label = `${name || "unit"} (${RANK_META[rank].label})`;

  return (
    <svg
      width={size}
      height={size}
      viewBox="-1 -1 16 16"
      shapeRendering="crispEdges"
      role="img"
      aria-label={label}
      data-rank-avatar={rank}
      className={cn("shrink-0 rounded-chip bg-board border border-hairline", className)}
    >
      {rows.flatMap((row, y) =>
        [...row].map((cell, x) =>
          cell === "." ? null : <rect key={`${x}:${y}`} x={x} y={y} width="1" height="1" fill={palette[cell]} />,
        ),
      )}
    </svg>
  );
}

export function RankBadge({
  name,
  role,
  rank: explicitRank,
  className,
}: {
  name: string;
  role?: string;
  rank?: AgentRank;
  className?: string;
}) {
  const rank = explicitRank || inferRank(name, role);
  const meta = RANK_META[rank];
  const cls =
    meta.tone === "warning"
      ? "bg-warn-soft text-warn"
      : meta.tone === "info"
        ? "bg-blue-soft text-info"
        : meta.tone === "success"
          ? "bg-ok-soft text-ok"
          : meta.tone === "violet"
            ? "bg-violet-soft text-violet"
            : "bg-track text-ink-2";
  return (
    <span className={cn("inline-flex items-center rounded-chip px-1.5 py-0.5 text-[12px] font-medium leading-4", cls, className)}>
      {meta.label}
    </span>
  );
}

// 18x12 crisp-edge pixel Bastion Citadel Gate for Graph command hierarchy
const BASTION_GATE_ROWS = [
  "bb..bbbb..bbbb..bb",
  "bbbbbbbbbbbbbbbbbb",
  ".bbbbbbbbbbbbbbbb.",
  "..ppp........ppp..",
  "..ppp..bbbb..ppp..",
  "..ppp........ppp..",
  "..ppp........ppp..",
  "..ppp........ppp..",
  "..ppp........ppp..",
  "..ppp........ppp..",
  ".ppppp......ppppp.",
  ".ppppp......ppppp.",
];

export function BastionGate({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 18 12"
      shapeRendering="crispEdges"
      aria-hidden="true"
      className={cn("block w-full", className)}
    >
      {BASTION_GATE_ROWS.flatMap((row, y) =>
        [...row].map((cell, x) => {
          if (cell === ".") return null;
          const opacity = cell === "b" ? 0.92 : 0.72;
          return <rect key={`${x}:${y}`} x={x} y={y} width="1" height="1" fill="currentColor" fillOpacity={opacity} />;
        }),
      )}
    </svg>
  );
}

// 14x12 crisp-edge pixel crown brand mark (used in header, favicon, and Garrison headings)
const PIXEL_CROWN_ROWS = [
  "......hh......",
  ".hh...gg...hh.",
  ".gg..gggg..gg.",
  ".ggg.gggg.ggg.",
  ".gggggggggggg.",
  ".gGrrrGGbbGgg.",
  ".gggggggggggg.",
  ".mmmmmmmmmmmm.",
  "..dddddddddd..",
];

export function PixelCrownLogo({
  size = 28,
  bare = false,
  className,
}: {
  size?: number;
  bare?: boolean;
  className?: string;
}) {
  const palette: Record<string, string> = {
    h: "#fef08a",
    g: "#facc15",
    G: "#eab308",
    m: "#ca8a04",
    d: "#92400e",
    r: "#ef4444",
    b: "#60a5fa",
  };
  const svg = (
    <svg
      width={bare ? size : Math.max(16, Math.round(size * 0.72))}
      height={bare ? size : Math.max(16, Math.round(size * 0.72))}
      viewBox="0 -1 14 12"
      shapeRendering="crispEdges"
      aria-hidden="true"
      className={bare ? className : undefined}
    >
      {PIXEL_CROWN_ROWS.flatMap((row, y) =>
        [...row].map((cell, x) =>
          cell === "." ? null : <rect key={`${x}:${y}`} x={x} y={y} width="1" height="1" fill={palette[cell]} />,
        ),
      )}
    </svg>
  );
  if (bare) return svg;
  return (
    <span
      data-testid="fleet-crown-logo"
      aria-hidden="true"
      style={{ width: size, height: size }}
      className={cn(
        "inline-flex shrink-0 items-center justify-center rounded-chip bg-[var(--ink-button)] border border-[var(--edge)]",
        className,
      )}
    >
      {svg}
    </span>
  );
}
