"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export interface AsyncState<T> {
  data: T | null;
  error: Error | null;
  loading: boolean;
  reload: () => void;
}

interface Settled<T> { key: string; data: T | null; error: Error | null }

/**
 * Loads data when `deps` change and exposes loading / error / reload. In-flight requests are aborted when the inputs change or
 * the component unmounts, and the previous data stays on screen while a reload is in flight (no flash of an empty state).
 * `deps` must be primitives (they are compared by value).
 */
export function useAsync<T>(load: (signal: AbortSignal) => Promise<T>, deps: readonly unknown[]): AsyncState<T> {
  const [nonce, setNonce] = useState(0);
  const [settled, setSettled] = useState<Settled<T>>({ key: "", data: null, error: null });
  const loadRef = useRef(load);
  const key = JSON.stringify([...deps, nonce]);

  useEffect(() => {
    loadRef.current = load;
  });

  useEffect(() => {
    const controller = new AbortController();
    loadRef.current(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setSettled({ key, data, error: null });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setSettled((s) => ({ key, data: s.data, error: error instanceof Error ? error : new Error("Request failed") }));
      });
    return () => controller.abort();
  }, [key]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const loading = settled.key !== key;
  return { data: settled.data, error: loading ? null : settled.error, loading, reload };
}
