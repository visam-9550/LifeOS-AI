"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { useAsync } from "@/hooks/use-async";
import { getMailCounts, scanActionItems } from "@/services/email";
import type { ActionScan, MailCounts } from "@/types/email";

const MAX_ROUNDS = 5; // a few conversations per round; at most this many rounds per visit keeps the work (and model use) bounded

interface MailActivity {
  counts: MailCounts | null;
  refreshCounts: (opts?: { followUps?: boolean }) => void;
  /** The automatic action-item check is running. */
  scanning: boolean;
  /** Totals of the last automatic check (summed over its rounds). */
  lastScan: { checked: number; skipped: number; failed: number; new: number; remaining: number } | null;
  /** Changes whenever new action items were found, so lists can reload. */
  actionsVersion: number;
  rescan: () => void;
  noteActionsFound: () => void;
}

const noop = () => undefined;
const Ctx = createContext<MailActivity>({ counts: null, refreshCounts: noop, scanning: false, lastScan: null, actionsVersion: 0, rescan: noop, noteActionsFound: noop });

export function useMailActivity(): MailActivity {
  return useContext(Ctx);
}

/**
 * Shared by the whole Email workspace: the folder/tab counts, and the automatic action-item check. The check starts when the page opens, runs a few
 * conversations per round while some remain, and never re-checks an email (the server remembers what was checked). Failures are quiet: a count or a
 * check that cannot run simply shows nothing, and the next visit tries again.
 */
export function MailActivityProvider({ children }: { children: React.ReactNode }) {
  const [nonce, setNonce] = useState(0);
  const [refreshFollowUps, setRefreshFollowUps] = useState(false);
  const counts = useAsync((signal) => getMailCounts({ refresh: refreshFollowUps }, signal), [nonce, refreshFollowUps]);
  const [scanning, setScanning] = useState(false);
  const [lastScan, setLastScan] = useState<MailActivity["lastScan"]>(null);
  const [actionsVersion, setActionsVersion] = useState(0);
  const busy = useRef(false);

  const refreshCounts = useCallback((opts?: { followUps?: boolean }) => {
    setRefreshFollowUps(!!opts?.followUps);
    setNonce((n) => n + 1);
  }, []);
  const noteActionsFound = useCallback(() => {
    setActionsVersion((v) => v + 1);
    setNonce((n) => n + 1);
  }, []);

  const run = useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    setScanning(true);
    const total = { checked: 0, skipped: 0, failed: 0, new: 0, remaining: 0 };
    try {
      for (let round = 0; round < MAX_ROUNDS; round++) {
        const out: ActionScan = await scanActionItems();
        if (out.running) break; // another tab is already checking
        total.checked += out.checked;
        total.failed += out.failed;
        total.new += out.new;
        total.skipped = round === 0 ? out.skipped : total.skipped;
        total.remaining = out.remaining;
        if (out.new > 0) setActionsVersion((v) => v + 1);
        setLastScan({ ...total });
        if (out.remaining === 0 || out.checked + out.failed === 0) break;
      }
    } catch {
      // not connected, offline or rate-limited: the check simply waits for the next visit
    } finally {
      busy.current = false;
      setScanning(false);
      setNonce((n) => n + 1);
    }
  }, []);

  // The follow-up number is worked out in the background on the server; ask again shortly (a few times at most) until it arrives.
  const followUpTries = useRef(0);
  const followUpsPending = !!counts.data && counts.data.follow_ups === null;
  useEffect(() => {
    if (!followUpsPending || followUpTries.current >= 3) return;
    const t = setTimeout(() => { followUpTries.current += 1; setNonce((n) => n + 1); }, 6000);
    return () => clearTimeout(t);
  }, [followUpsPending, counts.data]);

  useEffect(() => {
    // Starting an external process (the server-side check) when the workspace opens; its progress arrives later as state.
    const t = setTimeout(() => { void run(); }, 300);
    return () => clearTimeout(t);
  }, [run]);

  return (
    <Ctx.Provider value={{ counts: counts.data, refreshCounts, scanning, lastScan, actionsVersion, rescan: () => { void run(); }, noteActionsFound }}>
      {children}
    </Ctx.Provider>
  );
}

/** 1234 -> "1,234"; 12345 -> "12.3k"; null/undefined -> "". */
export function formatCount(n: number | null | undefined): string {
  if (n === null || n === undefined) return "";
  if (n >= 10000) return `${(n / 1000).toFixed(n >= 100000 ? 0 : 1)}k`;
  return n.toLocaleString();
}
