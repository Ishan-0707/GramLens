import { cn } from "@/lib/utils";

export type IndicatorTone = "healthy" | "warning" | "unavailable" | "info" | "neutral";

const toneMap: Record<IndicatorTone, { dot: string; pill: string }> = {
  healthy: {
    dot: "bg-emerald-500",
    pill: "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/60 dark:text-emerald-300",
  },
  warning: {
    dot: "bg-amber-500",
    pill: "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/60 dark:text-amber-300",
  },
  unavailable: {
    dot: "bg-red-500",
    pill: "border-red-200 bg-red-50 text-red-800 dark:border-red-900 dark:bg-red-950/60 dark:text-red-300",
  },
  info: {
    dot: "bg-blue-500",
    pill: "border-blue-200 bg-blue-50 text-blue-800 dark:border-blue-900 dark:bg-blue-950/60 dark:text-blue-300",
  },
  neutral: {
    dot: "bg-slate-400",
    pill: "border-border bg-muted text-muted-foreground",
  },
};

export interface StatusIndicatorProps {
  tone: IndicatorTone;
  label: string;
  pulse?: boolean;
  className?: string;
}

export function StatusIndicator({ tone, label, pulse = false, className }: StatusIndicatorProps) {
  const styles = toneMap[tone];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-medium",
        styles.pill,
        className
      )}
    >
      <span className="relative flex h-2 w-2">
        {pulse ? (
          <span
            className={cn(
              "absolute inline-flex h-full w-full animate-ping rounded-full opacity-75",
              styles.dot
            )}
          />
        ) : null}
        <span className={cn("relative inline-flex h-2 w-2 rounded-full", styles.dot)} />
      </span>
      {label}
    </span>
  );
}
