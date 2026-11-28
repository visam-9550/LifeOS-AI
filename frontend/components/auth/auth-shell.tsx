import { ShieldCheck, Sparkles, Workflow } from "lucide-react";
import { Brand } from "@/components/layout/brand";

export function AuthShell({ title, subtitle, children, footer }: { title: string; subtitle?: string; children: React.ReactNode; footer?: React.ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-2">
      <aside className="sidebar-scope dark relative hidden flex-col justify-between overflow-hidden p-10 lg:flex">
        <div className="absolute -top-32 -right-32 size-96 rounded-full bg-[#d4a84f]/15 blur-3xl" aria-hidden />
        <Brand className="relative text-lg" />
        <div className="relative max-w-md space-y-6">
          <h2 className="text-3xl leading-tight font-semibold tracking-tight">One assistant for the way you actually live and work.</h2>
          <ul className="space-y-3 text-sm text-[#d4d4d8]">
            <li className="flex gap-3"><Sparkles className="mt-0.5 size-4 shrink-0 text-[#d4a84f]" aria-hidden />Talk naturally — LifeOS AI understands what you mean.</li>
            <li className="flex gap-3"><Workflow className="mt-0.5 size-4 shrink-0 text-[#d4a84f]" aria-hidden />See which specialist agents a request belongs to, and why.</li>
            <li className="flex gap-3"><ShieldCheck className="mt-0.5 size-4 shrink-0 text-[#d4a84f]" aria-hidden />Your conversations stay private to your account.</li>
          </ul>
        </div>
        <p className="relative text-xs text-[#a1a1aa]">© LifeOS AI</p>
      </aside>
      <main className="flex items-center justify-center bg-background p-6 sm:p-10">
        <div className="w-full max-w-sm space-y-6">
          <Brand className="text-lg lg:hidden" />
          <div className="space-y-1.5">
            <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
            {subtitle && <p className="text-sm text-muted-foreground">{subtitle}</p>}
          </div>
          {children}
          {footer && <div className="text-center text-sm text-muted-foreground">{footer}</div>}
        </div>
      </main>
    </div>
  );
}
