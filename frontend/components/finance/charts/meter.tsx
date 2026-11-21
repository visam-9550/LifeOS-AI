import { CheckCircle2, OctagonAlert, TriangleAlert } from "lucide-react";

export type MeterLevel = "ok" | "warning" | "over" | "done";

interface Props {
  label: string;
  percent: number; // may exceed 100 (over budget)
  level?: MeterLevel;
  figure: string; // e.g. "INR 4,200.00 of INR 5,000.00"
  thresholds?: number[]; // marks on the track where warnings begin
  sub?: string;
}

const STATUS = {
  warning: { Icon: TriangleAlert, text: "Nearing limit", color: "var(--viz-warning)" },
  over: { Icon: OctagonAlert, text: "Over budget", color: "var(--viz-critical)" },
  done: { Icon: CheckCircle2, text: "Reached", color: "var(--viz-good)" },
} as const;

/**
 * One ratio against its limit. The track and fill are one hue; a status colour appears only when there is something to say, and
 * is always paired with an icon and a text label (never colour alone).
 */
export function Meter({ label, percent, level = "ok", figure, thresholds = [], sub }: Props) {
  const clamped = Math.max(0, Math.min(percent, 100));
  const status = level === "ok" ? null : STATUS[level];
  const fill = status ? status.color : "var(--viz-single)";
  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-3">
        <span className="truncate text-sm font-medium capitalize">{label}</span>
        <span className="flex shrink-0 items-center gap-1.5 text-sm tabular-nums">
          {status && <span className="flex items-center gap-1 text-xs font-medium"><status.Icon className="size-3.5" aria-hidden />{status.text}</span>}
          <span className="text-muted-foreground">{percent}%</span>
        </span>
      </div>
      <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={clamped}
           aria-valuetext={`${percent}% — ${figure}${status ? ` — ${status.text}` : ""}`}
           className="relative h-2.5 w-full overflow-hidden rounded-[5px] bg-[var(--viz-track)]">
        <div className="h-full rounded-r-[5px]" style={{ width: `${clamped}%`, background: fill }} />
        {thresholds.filter((t) => t > 0 && t < 100).map((t) => (
          <span key={t} aria-hidden className="absolute top-0 h-full w-0.5 bg-background" style={{ left: `${t}%` }} />
        ))}
      </div>
      <p className="text-xs tabular-nums text-muted-foreground">{figure}</p>
      {sub && <p className="text-xs text-muted-foreground">{sub}</p>}
    </div>
  );
}
