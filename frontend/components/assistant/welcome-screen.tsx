"use client";

import { BookOpen, CalendarClock, Sparkles, Wallet } from "lucide-react";

const PROMPTS = [
  { icon: BookOpen, text: "I want to learn Python for two hours tomorrow." },
  { icon: Wallet, text: "I spent ₹250 on lunch today." },
  { icon: CalendarClock, text: "Remind me to finish my project tomorrow." },
  { icon: Sparkles, text: "Explain what LangGraph is." },
];

export function WelcomeScreen({ name, onPick, disabled }: { name?: string; onPick: (text: string) => void; disabled?: boolean }) {
  return (
    <div className="mx-auto flex max-w-2xl flex-col items-center px-4 py-10 text-center sm:py-16">
      <span className="flex size-14 items-center justify-center gold-gradient rounded-2xl text-charcoal shadow-lg shadow-[#d4a84f]/25">
        <Sparkles className="size-7" aria-hidden />
      </span>
      <h1 className="mt-5 text-2xl font-semibold tracking-tight sm:text-3xl">
        {name ? `Hi ${name.split(" ")[0]}, what can I help with?` : "What can I help you with?"}
      </h1>
      <p className="mt-2 max-w-md text-sm text-muted-foreground">
        I’m your LifeOS AI assistant. Tell me what you want in plain language — I’ll understand the request,
        show you how I interpreted it, and prepare it for the right specialist agent.
      </p>
      <div className="mt-8 grid w-full gap-2 sm:grid-cols-2" role="list" aria-label="Suggested prompts">
        {PROMPTS.map(({ icon: Icon, text }) => (
          <button
            key={text}
            role="listitem"
            type="button"
            disabled={disabled}
            onClick={() => onPick(text)}
            className="flex items-start gap-3 rounded-xl border bg-card p-3 text-left text-sm shadow-xs transition-[background-color,border-color,box-shadow] outline-none hover:border-gold/40 hover:shadow-md focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
          >
            <Icon className="mt-0.5 size-4 shrink-0 text-gold-ink" aria-hidden />
            <span>{text}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
