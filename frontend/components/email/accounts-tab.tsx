"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertTriangle, CheckCircle2, Info, Mail, RefreshCw, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { EmptyState, ErrorState, errorMessage, LoadingBlock, SectionCard, Spinner } from "@/components/finance/ui-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { useAsync } from "@/hooks/use-async";
import { oauthErrorMessage } from "@/lib/email-errors";
import { formatDateTime } from "@/lib/email-format";
import { authorizeGmail, disconnectAccount, listAccounts } from "@/services/email";
import type { Account, AccountAccess } from "@/types/email";

const ACCESS_OPTIONS: { value: AccountAccess; title: string; text: string }[] = [
  { value: "read", title: "Read only", text: "LifeOS can search and read your mail to summarise it. It cannot create drafts or send anything." },
  { value: "read_write", title: "Read, draft and send", text: "Adds permission to save drafts and to send a message, but only after you confirm its exact content. Nothing is sent on its own." },
];

export function AccountsTab() {
  const router = useRouter();
  const params = useSearchParams();
  const { data, error, loading, reload } = useAsync((signal) => listAccounts(signal), []);
  const [access, setAccess] = useState<AccountAccess>("read");
  const [connecting, setConnecting] = useState<string | null>(null);
  const [removing, setRemoving] = useState<Account | null>(null);
  const [oauthError, setOauthError] = useState<string | null>(null);
  const handled = useRef(false);

  // Return from Google: ?connected=1 or ?error=<code>. Handle once, then clear the parameters.
  useEffect(() => {
    if (handled.current) return;
    const connected = params.get("connected");
    const code = params.get("error");
    if (!connected && !code) return;
    handled.current = true;
    if (connected) { toast.success("Your Google account is connected."); reload(); }
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (code) setOauthError(oauthErrorMessage(code));
    router.replace("/email", { scroll: false });
  }, [params, router, reload]);

  async function connect(mode: AccountAccess, key: string) {
    setConnecting(key);
    try {
      const { authorization_url } = await authorizeGmail(mode, "/email");
      window.location.assign(authorization_url);
    } catch (e) {
      toast.error(errorMessage(e));
      setConnecting(null);
    }
  }

  const accounts = data?.items ?? [];
  const full = !!data && accounts.length >= data.max_accounts;

  return (
    <div className="space-y-6">
      {oauthError && (
        <div role="alert" className="flex items-start gap-3 rounded-xl border border-destructive/40 bg-destructive/5 p-4 text-sm">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
          <p className="flex-1">{oauthError}</p>
          <Button type="button" variant="ghost" size="sm" onClick={() => setOauthError(null)}>Dismiss</Button>
        </div>
      )}

      <SectionCard title="Connected accounts" description={data ? `${accounts.length} of ${data.max_accounts} accounts connected.` : "Mail accounts LifeOS can read."}>
        {loading && !data ? <LoadingBlock label="Loading accounts" lines={2} />
          : error && !data ? <ErrorState error={error} onRetry={reload} />
          : accounts.length === 0 ? <EmptyState title="No account connected" hint="Connect Gmail below to search, summarise and draft replies. Your password is never shared with LifeOS." />
          : (
            <ul className="divide-y rounded-xl border bg-card shadow-xs" aria-label="Connected accounts">
              {accounts.map((a) => (
                <li key={a.id} className="flex flex-wrap items-center gap-3 p-4">
                  <Mail className="size-5 shrink-0 text-muted-foreground" aria-hidden />
                  <div className="min-w-0 flex-1 space-y-1">
                    <p className="truncate font-medium">{a.email}</p>
                    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                      <span className="capitalize">{a.provider}</span>
                      <StatusBadge account={a} />
                      <Badge variant="outline">{a.access === "read_write" ? "Can draft and send" : "Read-only"}</Badge>
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {a.connected_at ? `Connected ${formatDateTime(a.connected_at)}` : "Connection date unknown"}
                      {a.last_used_at ? ` · Last used ${formatDateTime(a.last_used_at)}` : " · Not used yet"}
                    </p>
                    {a.needs_reauth && <p className="text-xs text-destructive">Google access expired or was revoked. Reconnect to keep using this account.</p>}
                  </div>
                  <div className="flex gap-2">
                    {a.needs_reauth && (
                      <Button type="button" size="sm" disabled={!data?.configured || connecting !== null} onClick={() => connect(a.access === "read_write" ? "read_write" : "read", a.id)}>
                        {connecting === a.id ? <Spinner label="Opening Google" /> : <><RefreshCw />Reconnect</>}
                      </Button>
                    )}
                    <Button type="button" variant="outline" size="sm" aria-label={`Disconnect ${a.email}`} onClick={() => setRemoving(a)}><Trash2 />Disconnect</Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
      </SectionCard>

      <SectionCard title="Connect Gmail" description="You sign in on Google's own page. LifeOS only receives the permission you choose here.">
        {data && !data.configured && (
          <div role="note" className="flex gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm">
            <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
            <p>Gmail is not set up on this server: no Google client is configured, so accounts cannot be connected yet. Ask the person who runs LifeOS to add the Google client settings.</p>
          </div>
        )}
        <fieldset className="grid gap-3 sm:grid-cols-2" disabled={!data?.configured || full}>
          <legend className="sr-only">Access level</legend>
          {ACCESS_OPTIONS.map((o) => (
            <label key={o.value} className={`flex cursor-pointer gap-3 rounded-xl border p-4 text-sm ${access === o.value ? "border-primary bg-primary/5" : ""}`}>
              <input type="radio" name="gmail-access" value={o.value} checked={access === o.value} onChange={() => setAccess(o.value)} className="mt-1" />
              <span><span className="block font-medium">{o.title}</span><span className="text-muted-foreground">{o.text}</span></span>
            </label>
          ))}
        </fieldset>
        <div className="flex flex-wrap items-center gap-3">
          <Button type="button" disabled={!data?.configured || full || connecting !== null} onClick={() => connect(access, "new")}>
            {connecting === "new" ? <Spinner label="Opening Google" /> : <><CheckCircle2 />Connect Gmail</>}
          </Button>
          {full && <p role="status" className="text-sm text-muted-foreground">The limit of {data?.max_accounts} accounts is reached. Disconnect one to add another.</p>}
          {data && !full && <p className="text-xs text-muted-foreground">Up to {data.max_accounts} accounts.</p>}
        </div>
      </SectionCard>

      <Dialog open={removing !== null} onOpenChange={(open) => { if (!open) setRemoving(null); }}>
        {removing && <DisconnectDialog account={removing} onClose={() => setRemoving(null)} onDone={() => { setRemoving(null); reload(); }} />}
      </Dialog>
    </div>
  );
}

function StatusBadge({ account }: { account: Account }) {
  return account.needs_reauth || account.status === "needs_reauth"
    ? <Badge variant="outline" className="border-destructive/50 text-destructive"><AlertTriangle className="size-3" aria-hidden />Needs reconnecting</Badge>
    : <Badge variant="secondary"><CheckCircle2 className="size-3" aria-hidden />Active</Badge>;
}

function DisconnectDialog({ account, onClose, onDone }: { account: Account; onClose: () => void; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  async function confirm() {
    setBusy(true);
    try {
      await disconnectAccount(account.id);
      toast.success(`${account.email} was disconnected.`);
      onDone();
    } catch (e) {
      toast.error(errorMessage(e));
      setBusy(false);
    }
  }
  return (
    <DialogContent>
      <DialogHeader>
        <DialogTitle>Disconnect {account.email}?</DialogTitle>
        <DialogDescription>
          LifeOS will revoke its access at Google and delete the stored sign-in. Your mailbox is not changed. Drafts and action items already saved in LifeOS stay, but you will need to connect again to read mail.
        </DialogDescription>
      </DialogHeader>
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onClose} disabled={busy}>Keep connected</Button>
        <Button type="button" variant="destructive" onClick={confirm} disabled={busy}>{busy ? <Spinner label="Disconnecting" /> : "Disconnect"}</Button>
      </DialogFooter>
    </DialogContent>
  );
}
