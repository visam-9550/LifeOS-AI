import { Sparkles } from "lucide-react";
import { cn } from "@/lib/utils";

/** The LifeOS AI wordmark: a gold tile and "AI" in gold. On light surfaces the gold text uses the darker gold ink. */
export function Brand({ className }: { className?: string }) {
  return (
    <div className={cn("flex items-center gap-2.5 font-semibold tracking-tight", className)}>
      <span className="gold-gradient flex size-8 items-center justify-center rounded-lg text-charcoal shadow-sm">
        <Sparkles className="size-4" aria-hidden />
      </span>
      <span>
        LifeOS <span data-brand-accent className="text-gold-ink">AI</span>
      </span>
    </div>
  );
}
