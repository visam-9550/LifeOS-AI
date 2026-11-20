export function TypingIndicator() {
  return (
    <div role="status" aria-label="LifeOS AI is thinking" className="flex items-center gap-1 py-1">
      {[0, 150, 300].map((delay) => (
        <span key={delay} className="size-2 animate-bounce rounded-full bg-muted-foreground/60" style={{ animationDelay: `${delay}ms` }} />
      ))}
      <span className="sr-only">Thinking…</span>
    </div>
  );
}
