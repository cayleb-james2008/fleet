import { Toaster } from "sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { ThemeProvider, useTheme } from "@/chrome/theme";
import { Bench } from "@/bench/Bench";

function Shell() {
  const { theme } = useTheme();
  return (
    <TooltipProvider>
      <Bench />
      <Toaster
        position="bottom-right"
        theme={theme}
        style={{ "--normal-bg": "var(--surface)", "--normal-text": "var(--ink)", "--normal-border": "var(--hairline)", "--border-radius": "14px", fontSize: "14px" } as React.CSSProperties}
      />
    </TooltipProvider>
  );
}

export default function App() {
  return <ThemeProvider><Shell /></ThemeProvider>;
}
