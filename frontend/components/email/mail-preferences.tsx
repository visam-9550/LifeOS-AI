"use client";

import { useState } from "react";
import { toast } from "sonner";
import { errorMessage, LoadingBlock, Spinner } from "@/components/finance/ui-states";
import { MailError } from "@/components/email/mail-error";
import { BOXED } from "@/components/email/mail-reply-options";
import { LearnedPanel } from "@/components/email/mail-prefs-learned";
import { ChipToggle, PrefSection, TagInput } from "@/components/email/mail-prefs-fields";
import { SenderEditor } from "@/components/email/mail-prefs-senders";
import { Button } from "@/components/ui/button";
import { DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useAsync } from "@/hooks/use-async";
import { PRIORITY_HINT, PRIORITY_LABEL } from "@/lib/email-priority";
import { getPreferences, savePreferences } from "@/services/email-priority";
import { PRIORITIES, type Preferences, type PreferencesOut, type Priority } from "@/types/email-priority";

const SUGGESTED_KEYWORDS = ["Urgent", "Action required", "Payment pending", "Invoice", "Meeting", "Interview", "Project deadline", "Approval required", "Contract", "Offer letter",
  "Application status", "Production issue", "Client feedback"];

function toDraft(p: PreferencesOut): Preferences {
  return {
    categories: p.categories, custom_categories: p.custom_categories, senders: p.senders, keywords: p.keywords, priority_notes: p.priority_notes, action_types: p.action_types,
    exclusions: p.exclusions, custom_exclusions: p.custom_exclusions, reply_name: p.reply_name, reply_signature: p.reply_signature, learning_enabled: p.learning_enabled,
  };
}

/** The settings that tell the AI what matters to this user. Loaded when the dialog opens; saving makes older verdicts stale so mail is re-rated. */
export function MailPreferencesContent({ accountId, onSaved, onClose }: { accountId?: string; onSaved: (out: PreferencesOut) => void; onClose: () => void }) {
  const { data, error, loading, reload } = useAsync((signal) => getPreferences(accountId, signal), [accountId]);
  return (
    <DialogContent className="max-h-[92vh] max-w-3xl overflow-y-auto">
      <DialogHeader>
        <DialogTitle>Important email preferences</DialogTitle>
        <DialogDescription>Tell the AI what matters to you. It reads your recent mail against these settings and explains every choice. It never sends, deletes, archives or changes anything.</DialogDescription>
      </DialogHeader>
      {loading && !data ? <LoadingBlock label="Loading your preferences" lines={4} />
        : error && !data ? <MailError error={error} onRetry={reload} />
        : data && <PrefsForm key={data.version} initial={data} accountId={accountId} onSaved={onSaved} onClose={onClose} />}
    </DialogContent>
  );
}

function PrefsForm({ initial, accountId, onSaved, onClose }: { initial: PreferencesOut; accountId?: string; onSaved: (out: PreferencesOut) => void; onClose: () => void }) {
  const [draft, setDraft] = useState<Preferences>(() => toDraft(initial));
  const [learned, setLearned] = useState(initial.learned);
  const [saving, setSaving] = useState(false);
  const set = <K extends keyof Preferences>(key: K, value: Preferences[K]) => setDraft((d) => ({ ...d, [key]: value }));
  const { options } = initial;
  const setNote = (level: Priority, text: string) => set("priority_notes", { ...draft.priority_notes, [level]: text });

  async function save() {
    setSaving(true);
    try {
      const out = await savePreferences(draft, accountId);
      toast.success("Preferences saved. Your mail will be rated against them.");
      onSaved(out);
      onClose();
    } catch (e) {
      toast.error(errorMessage(e));
      setSaving(false);
    }
  }

  return (
    <div className="space-y-5">
      <PrefSection title="What kinds of email matter to you?" hint="Choose as many as you like, and add your own.">
        <ChipToggle label="Important kinds of email" options={options.categories} selected={draft.categories} onChange={(v) => set("categories", v)} />
        <TagInput id="pref-custom-cat" label="Your own kinds of important email" values={draft.custom_categories} onChange={(v) => set("custom_categories", v)} placeholder="Add your own, e.g. Open-source maintainers" max={20} />
      </PrefSection>

      <PrefSection title="Important people and companies" hint="Mail from these gets more attention. Mark someone VIP and their mail is never ranked below High.">
        <SenderEditor senders={draft.senders} onChange={(v) => set("senders", v)} />
      </PrefSection>

      <PrefSection title="Keywords and topics" hint="The AI understands meaning, so “contract” also finds an email about signing an agreement.">
        <TagInput id="pref-keywords" label="Keywords and topics" values={draft.keywords} onChange={(v) => set("keywords", v)} placeholder="Add a word, phrase or topic" max={60} />
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Suggested keywords">
          <span className="text-xs text-muted-foreground">Suggestions:</span>
          {SUGGESTED_KEYWORDS.filter((k) => !draft.keywords.some((x) => x.toLowerCase() === k.toLowerCase())).map((k) => (
            <button key={k} type="button" onClick={() => set("keywords", [...draft.keywords, k])}
                    className="rounded-full border px-2.5 py-0.5 text-xs text-muted-foreground outline-none hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring">+ {k}</button>
          ))}
        </div>
      </PrefSection>

      <PrefSection title="What each priority level means to you" hint="Optional. Describe it in your words; the defaults are shown as hints.">
        <div className="grid gap-3 sm:grid-cols-2">
          {PRIORITIES.map((level) => (
            <div key={level} className="space-y-1">
              <label htmlFor={`pref-level-${level}`} className="text-xs font-medium">{PRIORITY_LABEL[level]} <span className="font-normal text-muted-foreground">({PRIORITY_HINT[level].toLowerCase()})</span></label>
              <Input id={`pref-level-${level}`} value={draft.priority_notes[level] ?? ""} maxLength={300} placeholder={options.default_priority_notes[level]} onChange={(e) => setNote(level, e.target.value)} />
            </div>
          ))}
        </div>
      </PrefSection>

      <PrefSection title="Which emails need your attention?" hint="Mail that asks for one of these is lifted so you do not miss it.">
        <ChipToggle label="Kinds of action" options={options.actions} selected={draft.action_types} onChange={(v) => set("action_types", v)} />
      </PrefSection>

      <PrefSection title="What should rank lower?" hint="Automated mail that matters, such as a bank alert, an invoice or a security notice, is never pushed down.">
        <ChipToggle label="Kinds of email to rank lower" options={options.exclusions} selected={draft.exclusions} onChange={(v) => set("exclusions", v)} />
        <TagInput id="pref-custom-ex" label="Your own kinds to rank lower" values={draft.custom_exclusions} onChange={(v) => set("custom_exclusions", v)} placeholder="Add your own, e.g. Recruiter cold emails" max={20} />
      </PrefSection>

      <PrefSection title="How you sign your replies" hint="Used by “Reply with AI”. Leave blank to use your account name.">
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1">
            <label htmlFor="pref-name" className="text-xs font-medium">Name</label>
            <Input id="pref-name" value={draft.reply_name ?? ""} maxLength={80} onChange={(e) => set("reply_name", e.target.value || null)} />
          </div>
          <div className="space-y-1 sm:row-span-2">
            <label htmlFor="pref-signature" className="text-xs font-medium">Signature (replaces the generated sign-off)</label>
            <Textarea id="pref-signature" className={BOXED} rows={4} maxLength={500} value={draft.reply_signature ?? ""} placeholder={"Best regards,\nYour Name\nYour title"} onChange={(e) => set("reply_signature", e.target.value || null)} />
          </div>
        </div>
      </PrefSection>

      <PrefSection title="Learned from your corrections" hint="Review or remove anything the app picked up.">
        <LearnedPanel items={learned} enabled={draft.learning_enabled} onToggle={(on) => set("learning_enabled", on)} accountId={accountId}
                      onChange={(out) => setLearned(out.learned)} />
      </PrefSection>

      <DialogFooter>
        <span aria-live="polite">{saving && <Spinner label="Saving" />}</span>
        <Button type="button" variant="ghost" onClick={onClose} disabled={saving}>Cancel</Button>
        <Button type="button" onClick={save} disabled={saving}>Save preferences</Button>
      </DialogFooter>
    </div>
  );
}
