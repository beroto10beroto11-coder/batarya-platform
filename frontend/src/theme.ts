import { useEffect, useState } from "react";

const VARS = [
  "--text", "--muted", "--border", "--grid-line", "--panel",
  "--c-base", "--c-rule", "--c-opt", "--c-upper", "--c-price", "--c-pv", "--danger", "--accent",
] as const;

export type Theme = Record<(typeof VARS)[number], string>;

function read(): Theme {
  const cs = getComputedStyle(document.documentElement);
  return Object.fromEntries(VARS.map((v) => [v, cs.getPropertyValue(v).trim()])) as Theme;
}

/** CSS değişkenlerini okur; açık/koyu tema değişince grafikler yeniden renklenir. */
export function useTheme(): Theme {
  const [t, setT] = useState<Theme>(read);
  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const on = () => setT(read());
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return t;
}

export function strategyColor(t: Theme, name: string): string {
  if (name.startsWith("Bataryasız")) return t["--c-base"];
  if (name.startsWith("Basit")) return t["--c-rule"];
  if (name.startsWith("Teorik")) return t["--c-upper"];
  return t["--c-opt"];
}

export function baseChart(t: Theme) {
  return {
    textStyle: { color: t["--text"], fontFamily: "system-ui, sans-serif" },
    grid: { left: 64, right: 64, top: 72, bottom: 40 },
    tooltip: {
      trigger: "axis" as const,
      backgroundColor: t["--panel"],
      borderColor: t["--border"],
      textStyle: { color: t["--text"] },
    },
    legend: { top: 0, textStyle: { color: t["--muted"] } },
  };
}

export function axis(t: Theme, extra: Record<string, unknown> = {}) {
  return {
    axisLine: { lineStyle: { color: t["--border"] } },
    axisLabel: { color: t["--muted"] },
    splitLine: { lineStyle: { color: t["--grid-line"] } },
    nameTextStyle: { color: t["--muted"] },
    ...extra,
  };
}
