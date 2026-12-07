import { cn } from "@/lib/utils";

export function BrandMark({ className }: { className?: string }) {
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-[0_8px_24px_hsl(var(--primary)/0.22)]">
        <svg
          viewBox="0 0 24 24"
          className="h-4 w-4"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          aria-hidden="true"
        >
          <path d="M12 3L4 7.5v9L12 21l8-4.5v-9L12 3z" />
          <circle cx="12" cy="12" r="2.5" />
          <path d="M12 3v6.5M12 14.5V21M4 7.5l5.5 3.2M14.5 13.3L20 16.5" strokeOpacity="0.65" />
        </svg>
      </div>
      <div className="leading-none">
        <span className="block text-sm font-semibold tracking-tight text-foreground">GramLens</span>
        <span className="block text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
          Rural Intelligence
        </span>
      </div>
    </div>
  );
}
