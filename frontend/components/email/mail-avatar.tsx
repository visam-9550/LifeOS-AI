import { avatarHue, initials } from "@/lib/email-body";
import { cn } from "@/lib/utils";
import type { Address } from "@/types/email";

/** Gmail-style round avatar: the sender's initials on a colour that is the same for the same address every time. Decorative: the name is always next to it. */
export function MailAvatar({ address, className }: { address: Address | null | undefined; className?: string }) {
  const hue = avatarHue((address?.email ?? "?").toLowerCase());
  return (
    <span aria-hidden className={cn("inline-flex size-10 shrink-0 select-none items-center justify-center rounded-full text-sm font-medium text-white", className)}
          style={{ backgroundColor: `hsl(${hue} 48% 40%)` }}>
      {initials(address)}
    </span>
  );
}
