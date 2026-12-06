// Install lines, copied character for character from STACK.lock.md (the commands that were run). Each is a template
// literal on its own so scripts/check-commands.py can find it and fail if the lock file does not record it.
export const INSTALL = {
  cossButton: [
    `npx --yes shadcn@latest add @coss/button --yes`,
  ],
  coss: [
    `npx --yes shadcn@latest add @coss/input-group @coss/kbd @coss/tabs @coss/badge @coss/avatar @coss/table @coss/tooltip @coss/segmented-control --yes`,
  ],
  mp: [
    `npx --yes shadcn@latest add "https://motion-primitives.com/c/morphing-dialog.json" "https://motion-primitives.com/c/animated-background.json" "https://motion-primitives.com/c/sliding-number.json" "https://motion-primitives.com/c/text-morph.json" --yes`,
  ],
  mpDock: [
    `npx --yes shadcn@latest add "https://motion-primitives.com/c/dock.json" --yes`,
  ],
  mpInView: [
    `npx --yes shadcn@latest add "https://motion-primitives.com/c/in-view.json" --yes`,
  ],
  mpAnimatedGroup: [
    `npx --yes shadcn@latest add "https://motion-primitives.com/c/animated-group.json" --yes`,
  ],
  mpSpotlight: [
    `npx --yes shadcn@latest add "https://motion-primitives.com/c/spotlight.json" --yes`,
  ],
  mpBorderTrail: [
    `npx --yes shadcn@latest add "https://motion-primitives.com/c/border-trail.json" --yes`,
  ],
  mpTextShimmer: [
    `npx --yes shadcn@latest add "https://motion-primitives.com/c/text-shimmer.json" --yes`,
  ],
  mpTransitionPanel: [
    `npx --yes shadcn@latest add "https://motion-primitives.com/c/transition-panel.json" --yes`,
  ],
  mpScrollProgress: [
    `npx --yes shadcn@latest add "https://motion-primitives.com/c/scroll-progress.json" --yes`,
  ],
  mpMagnetic: [
    `npx --yes shadcn@latest add "https://motion-primitives.com/c/magnetic.json" --yes`,
  ],
  cultTexture: [
    `npx --yes shadcn@latest add @cult-ui/texture-button --yes`,
  ],
  cultIsland: [
    `npx --yes shadcn@latest add @cult-ui/dynamic-island @cult-ui/expandable --yes`,
  ],
  kiboKanban: [
    `npx --yes kibo-ui@latest add kanban relative-time avatar-stack`,
  ],
  kiboGantt: [
    `npx --yes kibo-ui@latest add gantt calendar pill list`,
  ],
  engines: [
    `npm install --ignore-scripts motion sonner vaul`,
  ],
} as const;

const TREMOR_BASE = "https://raw.githubusercontent.com/tremorlabs/tremor/ca4d588f47820ff3d514d37fa4ee08a4222dec11/";
/** Tremor Raw has no CLI: the lock file records files fetched with curl from one pinned commit, then these npm lines. */
export const tremor = (file: string, npm: "charts" | "tooltip" | "none" = "none"): string[] => [
  `copied in, no CLI: curl from ${TREMOR_BASE} (file ${file})`,
  ...(npm === "charts" ? [`npm install --ignore-scripts tailwind-variants recharts@^2.15.2 @radix-ui/react-hover-card`] : []),
  ...(npm === "tooltip" ? [`npm install --ignore-scripts @radix-ui/react-tooltip`] : []),
];
