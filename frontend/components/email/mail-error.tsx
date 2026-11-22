"use client";

import Link from "next/link";
import { ErrorState } from "@/components/finance/ui-states";
import { mailErrorKind } from "@/lib/email-errors";

/** ErrorState plus the right next step: Reconnect when access expired, the Accounts tab when no account is connected. */
export function MailError({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const kind = mailErrorKind(error);
  return (
    <div className="space-y-2">
      <ErrorState error={error} onRetry={kind === "other" ? onRetry : undefined} />
      {kind === "reauth" && (
        <p className="text-sm">Your Google access expired or was revoked. <Link href="/email" className="font-medium underline">Reconnect the account</Link> to continue.</p>
      )}
      {kind === "not_connected" && (
        <p className="text-sm">No mail account is connected yet. <Link href="/email" className="font-medium underline">Open the Accounts tab</Link> to connect Gmail.</p>
      )}
    </div>
  );
}
