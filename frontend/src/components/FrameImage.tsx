import { ExternalLink, ImageOff, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { frameUrl, maskHome } from "@/lib/humanize";
import { cn } from "@/lib/utils";
import { openFileInAuxPane } from "@/sidecar";

interface FrameImageProps {
  swarmId: string;
  path: string;
  alt: string;
  version?: number | string;
  className?: string;
  imgClassName?: string;
  priority?: "high" | "lazy" | "auto";
  compact?: boolean;
  actionLabel?: string;
  onClick?: () => void;
  testId?: string;
}

export function FrameImage({
  swarmId,
  path,
  alt,
  version,
  className,
  imgClassName,
  priority = "auto",
  compact = false,
  actionLabel,
  onClick,
  testId,
}: FrameImageProps) {
  const [retryCount, setRetryCount] = useState(0);
  const [status, setStatus] = useState<"loading" | "loaded" | "retrying" | "error">("loading");
  const baseSrc = frameUrl(swarmId, path, version);
  const src = frameUrl(swarmId, path, version, retryCount);
  const fileName = maskHome(path).split("/").pop() || "screenshot";

  useEffect(() => {
    setRetryCount(0);
    setStatus("loading");
  }, [baseSrc]);

  useEffect(() => {
    if (status !== "retrying") return;
    const timer = window.setTimeout(() => {
      setRetryCount((c) => c + 1);
      setStatus("loading");
    }, 600);
    return () => window.clearTimeout(timer);
  }, [status]);

  const handleError = () => {
    if (retryCount === 0) {
      setStatus("retrying");
    } else {
      setStatus("error");
    }
  };

  if (status === "error") {
    return (
      <div
        data-testid={testId ? `${testId}-fallback` : "frame-image-fallback"}
        className={cn(
          "flex flex-col items-center justify-center gap-2 rounded-md border border-hairline bg-board px-3 py-4 text-center text-ink-2",
          className,
        )}
      >
        <ImageOff className="size-4 shrink-0 text-icon" strokeWidth={1.5} aria-hidden="true" />
        <div className="min-w-0 max-w-full space-y-0.5">
          <p className="text-[13px] font-medium text-ink">Preview unavailable</p>
          <p className="truncate font-mono text-[12px] text-ink-3 tabular-nums">{fileName}</p>
        </div>
        {!compact && (
          <div className="flex flex-wrap items-center justify-center gap-1.5 pt-0.5">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="fleet-press"
              onClick={() => {
                setRetryCount((c) => c + 1);
                setStatus("loading");
              }}
            >
              <RefreshCw className="size-3.5 shrink-0" strokeWidth={1.5} />
              <span>Retry</span>
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="fleet-press"
              onClick={() => openFileInAuxPane(path)}
            >
              <ExternalLink className="size-3.5 shrink-0" strokeWidth={1.5} />
              <span>Open file</span>
            </Button>
          </div>
        )}
      </div>
    );
  }

  const frameContent = (
    <>
      {status !== "loaded" && (
        <span
          aria-hidden="true"
          className="absolute inset-0 bg-track/45"
        />
      )}
      <img
        src={src}
        alt={alt}
        data-testid={testId}
        loading={priority === "lazy" ? "lazy" : undefined}
        fetchPriority={priority === "high" ? "high" : undefined}
        onLoad={() => setStatus("loaded")}
        onError={handleError}
        className={cn(
          imgClassName,
          status === "loaded" ? "opacity-100" : "opacity-0",
          "transition-opacity duration-(--dur-press) ease-(--ease-house) motion-reduce:transition-none",
        )}
      />
    </>
  );

  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        aria-label={actionLabel || alt}
        className={cn(
          "fleet-tr relative block cursor-pointer overflow-hidden bg-transparent p-0 text-left focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
          className,
        )}
      >
        {frameContent}
      </button>
    );
  }

  return (
    <div className={cn("relative overflow-hidden", className)}>
      {frameContent}
    </div>
  );
}
