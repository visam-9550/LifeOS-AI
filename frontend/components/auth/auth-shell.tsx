import { ShieldCheck, Sparkles, Workflow } from "lucide-react";
import { Brand } from "@/components/layout/brand";

export function AuthShell({ title, subtitle, children, footer }: { title: string; subtitle?: string; children: React.ReactNode; footer?: React.ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-2">
      <aside className="relative hidden flex-col justify-between overflow-hidden bg-primary p-10 text-primary-foreground lg:flex">
        <div className="absolute -top-24 -right-24 size-96 rounded-full bg-white/10 blur-3xl" aria-hidden />
        <Brand className="relative text-lg [&>span:first-child]:bg-white/15 [&_span.text-primary]:text-white" />
        <div className="relative max-w-md space-y-6">
          <h2 className="text-3xl leading-tight font-semibold tracking-tight">One assistant for the way you actually live and work.</h2>
          <ul className="space-y-3 text-sm text-primary-foreground/85">
            <li className="flex gap-3"><Sparkles className="mt-0.5 size-4 shrink-0" aria-hidden />Talk naturally — LifeOS AI understands what you mean.</li>
            <li className="flex gap-3"><Workflow className="mt-0.5 size-4 shrink-0" aria-hidden />See which specialist agents a request belongs to, and why.</li>
            <li className="flex gap-3"><ShieldCheck className="mt-0.5 size-4 shrink-0" aria-hidden />Your conversations stay private to your account.</li>
          </ul>
        </div>
        <p className="relative text-xs text-primary-foreground/60">© LifeOS AI</p>
      </aside>
      <main className="flex items-center justify-center p-6 sm:p-10">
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
