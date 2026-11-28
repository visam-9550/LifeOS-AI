import { cn } from "@/lib/utils";
import type { DraftStructure } from "@/types/email-drafts";

function Para({ text, className }: { text: string; className?: string }) {
  return <p className={cn("whitespace-pre-wrap break-words", className)}>{text}</p>;
}

/**
 * The email as it will look: greeting, short paragraphs, closing line, then the sign-off. Uses the AI's own structure while the text is unchanged;
 * once the user has edited the text it is laid out from the text itself (blank lines separate paragraphs). Plain text only, never HTML.
 */
export function EmailPreview({ text, structure }: { text: string; structure?: DraftStructure | null }) {
  if (structure) {
    return (
      <div className="space-y-4 text-sm leading-relaxed">
        <Para text={structure.greeting} />
        {structure.body.map((p, i) => <Para key={i} text={p} />)}
        {structure.closing && <Para text={structure.closing} />}
        <Para text={structure.signature} className="text-muted-foreground" />
      </div>
    );
  }
  const blocks = text.split(/\n{2,}/).map((b) => b.trim()).filter(Boolean);
  return (
    <div className="space-y-4 text-sm leading-relaxed">
      {blocks.length === 0 ? <p className="text-muted-foreground">(empty)</p> : blocks.map((b, i) => <Para key={i} text={b} className={i === blocks.length - 1 && blocks.length > 2 ? "text-muted-foreground" : undefined} />)}
    </div>
  );
}
