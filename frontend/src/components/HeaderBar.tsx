import { Settings } from "lucide-react";
import { PixelCrownLogo } from "@/components/RankAvatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { TextMorph } from "@/components/ui/text-morph";
import { maskHome } from "@/lib/humanize";

interface HeaderBarProps {
  title: string;
  statusLabel: "Working" | "Needs input" | "Waiting" | "Done";
  statusVariant: "info" | "warning" | "secondary" | "success";
  onOpenSettings: () => void;
}

export function HeaderBar({ title, statusLabel, statusVariant, onOpenSettings }: HeaderBarProps) {
  return (
    <header className="sticky top-0 z-20 flex h-13 shrink-0 items-center justify-between gap-2 border-b border-hairline bg-surface px-3">
      <div className="flex min-w-0 flex-1 items-center gap-2.5">
        <PixelCrownLogo size={26} />
        <h1 className="truncate text-[15px] font-medium tracking-[-0.01em] text-ink">
          {maskHome(title || "Fleet")}
        </h1>
      </div>

      <div className="flex shrink-0 items-center gap-1.5">
        <Badge
          variant={statusVariant}
          size="lg"
          data-testid="header-status-badge"
          className="rounded-full px-2.5 text-xs font-medium"
        >
          <TextMorph as="span">{statusLabel}</TextMorph>
        </Badge>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="Open settings"
          className="fleet-press text-icon hover:text-ink"
          onClick={onOpenSettings}
        >
          <Settings className="size-4" strokeWidth={1.5} />
        </Button>
      </div>
    </header>
  );
}
