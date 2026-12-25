import { Moon, Sun } from "lucide-react";

import { Button } from "@/components/ui/button";
import { saveTheme, useTheme } from "@/lib/theme";

export function ThemeToggle() {
  const next = useTheme() === "dark" ? "light" : "dark";
  const label = `Switch to ${next} theme`;
  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label={label}
      title={label}
      onClick={() => {
        saveTheme(next);
      }}
    >
      {next === "light" ? <Sun /> : <Moon />}
    </Button>
  );
}
