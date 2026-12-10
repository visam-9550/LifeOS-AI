"use client";

import { useState } from "react";
import { ExternalLink, Plus, Search, ShoppingBasket, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { EmptyState, ErrorState, LoadingBlock, Spinner, errorMessage } from "@/components/finance/ui-states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAsync } from "@/hooks/use-async";
import { cn } from "@/lib/utils";
import { getResearchStatus } from "@/services/research";
import {
  type Product, type ProductSearch, type ShoppingItem, addShoppingItem, clearBought, deleteShoppingItem, listShopping, searchProducts, updateShoppingItem,
} from "@/services/shopping";

function ItemRow({ item, onChanged }: { item: ShoppingItem; onChanged: () => void }) {
  const done = item.status === "bought";
  async function act(job: () => Promise<unknown>) {
    try {
      await job();
      onChanged();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }
  return (
    <li className="group flex items-start gap-3 rounded-lg px-2 py-2 hover:bg-accent/60">
      <input type="checkbox" checked={done} aria-label={done ? `Mark ${item.name} as not bought` : `Mark ${item.name} as bought`} className="mt-1 size-4 accent-[var(--gold)]"
             onChange={() => void act(() => updateShoppingItem(item.id, { status: done ? "open" : "bought" }))} />
      <div className="min-w-0 flex-1">
        <p className={cn("text-sm font-medium", done && "text-muted-foreground line-through")}>{item.quantity > 1 && <span className="tabular-nums">{item.quantity} × </span>}{item.name}</p>
        {(item.notes || item.price || item.url) && (
          <p className="flex flex-wrap gap-x-3 text-xs text-muted-foreground">
            {item.notes && <span>{item.notes}</span>}
            {item.price && <span>{item.price}</span>}
            {item.url && <a href={item.url} target="_blank" rel="noopener noreferrer nofollow" className="inline-flex items-center gap-1 text-gold-ink hover:underline">Link<ExternalLink className="size-3" aria-hidden /></a>}
          </p>
        )}
      </div>
      <Button variant="ghost" size="icon-sm" aria-label={`Remove ${item.name}`} className="opacity-60 group-hover:opacity-100" onClick={() => void act(() => deleteShoppingItem(item.id))}><Trash2 /></Button>
    </li>
  );
}

function ProductCard({ p, onSave }: { p: Product; onSave: () => void }) {
  return (
    <li className="flex flex-col gap-2 rounded-xl border bg-card p-3 shadow-xs">
      <div className="flex items-start justify-between gap-2">
        <p className="font-medium">{p.name}</p>
        <span className={cn("shrink-0 text-sm tabular-nums", p.price ? "font-semibold" : "text-xs text-muted-foreground")}>{p.price ?? "Price not shown"}</span>
      </div>
      {p.why && <p className="text-sm text-muted-foreground">{p.why}</p>}
      {p.specs.length > 0 && <ul className="flex flex-wrap gap-1">{p.specs.map((s) => <li key={s} className="rounded bg-muted px-1.5 py-0.5 text-[11px]">{s}</li>)}</ul>}
      <div className="mt-auto flex items-center justify-between gap-2 pt-1">
        {p.url ? <a href={p.url} target="_blank" rel="noopener noreferrer nofollow" className="inline-flex items-center gap-1 text-xs text-gold-ink hover:underline">{p.source}<ExternalLink className="size-3" aria-hidden /></a> : <span />}
        <Button size="sm" variant="secondary" onClick={onSave}><Plus />Add to list</Button>
      </div>
    </li>
  );
}

/** The Shopping page: a shopping list, and product suggestions from live web sources. Nothing is ever bought from here. */
export function ShoppingWorkspace() {
  const [nonce, setNonce] = useState(0);
  const list = useAsync((signal) => listShopping(signal), [nonce]);
  const status = useAsync((signal) => getResearchStatus(signal).catch(() => ({ available: false, provider: null, note: "" })), []);
  const [name, setName] = useState("");
  const [q, setQ] = useState("");
  const [budget, setBudget] = useState("");
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<ProductSearch | null>(null);
  const [searchError, setSearchError] = useState<unknown>(null);
  const refresh = () => setNonce((n) => n + 1);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    const text = name.trim();
    if (!text) return;
    try {
      const out = await addShoppingItem({ name: text });
      if (out.already.length) toast.info(`${out.already[0]} is already on your list.`);
      setName("");
      refresh();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  async function search(e: React.FormEvent) {
    e.preventDefault();
    if (q.trim().length < 2) return;
    setSearching(true);
    setSearchError(null);
    try {
      setResults(await searchProducts(q.trim(), budget.trim()));
    } catch (err) {
      setSearchError(err);
    } finally {
      setSearching(false);
    }
  }

  async function save(p: Product) {
    try {
      const out = await addShoppingItem({ name: p.name, price: p.price, url: p.url });
      toast.success(out.added.length ? `Added ${p.name} to your list.` : `${p.name} is already on your list.`);
      refresh();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  const open = list.data?.items.filter((i) => i.status === "open") ?? [];
  const bought = list.data?.items.filter((i) => i.status === "bought") ?? [];

  return (
    <div className="mx-auto grid w-full max-w-6xl gap-4 p-4 sm:p-6 lg:grid-cols-[360px_1fr]">
      <section className="space-y-3 self-start rounded-2xl border bg-card p-4 shadow-xs" aria-labelledby="list-heading">
        <div className="flex items-center justify-between">
          <h1 id="list-heading" className="text-lg font-semibold">Shopping list</h1>
          {list.data && <span className="text-xs text-muted-foreground">{list.data.open} to buy</span>}
        </div>
        <form onSubmit={add} className="flex gap-2">
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Add an item, e.g. 2 notebooks" aria-label="Add an item" maxLength={200} />
          <Button type="submit" disabled={!name.trim()}><Plus />Add</Button>
        </form>
        {list.error && !list.data && <ErrorState error={list.error} onRetry={list.reload} />}
        {!list.data && !list.error && <LoadingBlock lines={3} label="Loading your list" />}
        {list.data && list.data.items.length === 0 && <EmptyState title="Your list is empty." hint="Add items here, or ask the Assistant: “add milk and eggs to my shopping list”." />}
        <ul className="-mx-2">{open.map((i) => <ItemRow key={i.id} item={i} onChanged={refresh} />)}</ul>
        {bought.length > 0 && (
          <details className="group">
            <summary className="flex cursor-pointer items-center justify-between text-xs text-muted-foreground">
              <span>Bought ({bought.length})</span>
              <Button variant="ghost" size="sm" className="h-6 text-xs" onClick={(e) => { e.preventDefault(); void clearBought().then(refresh); }}>Clear bought</Button>
            </summary>
            <ul className="-mx-2 mt-1">{bought.map((i) => <ItemRow key={i.id} item={i} onChanged={refresh} />)}</ul>
          </details>
        )}
      </section>

      <section className="min-w-0 space-y-4" aria-labelledby="find-heading">
        <div className="space-y-3 rounded-2xl border bg-card p-4 shadow-xs">
          <h2 id="find-heading" className="font-semibold">Find products</h2>
          {status.data && !status.data.available ? (
            <p className="text-sm text-muted-foreground">Product search needs web search, which isn&apos;t set up on this server. The shopping list works without it.</p>
          ) : (
            <form onSubmit={search} className="flex flex-wrap gap-2">
              <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="What are you looking for? e.g. running shoes for flat feet" aria-label="What are you looking for?" className="min-w-56 flex-1" maxLength={300} />
              <Input value={budget} onChange={(e) => setBudget(e.target.value)} placeholder="Budget, e.g. Rs 3000" aria-label="Budget" className="w-40" maxLength={40} />
              <Button type="submit" disabled={searching || q.trim().length < 2}>{searching ? <Spinner label="Searching" /> : <><Search />Search</>}</Button>
            </form>
          )}
          <p className="text-xs text-muted-foreground">Suggestions come from live web sources. Prices are shown only when a source states them, and nothing is ever bought for you.</p>
        </div>
        {searchError != null && <ErrorState error={searchError} />}
        {searching && <LoadingBlock lines={3} label="Searching for products" />}
        {!searching && results && (
          results.products.length === 0
            ? <EmptyState title="No specific products found." hint="Try different words, or remove the budget." />
            : (
              <div className="space-y-3">
                <ul className="grid gap-3 sm:grid-cols-2">{results.products.map((p) => <ProductCard key={p.name} p={p} onSave={() => void save(p)} />)}</ul>
                {results.notes.length > 0 && <ul className="space-y-1 text-xs text-muted-foreground">{results.notes.map((n) => <li key={n}>• {n}</li>)}</ul>}
              </div>
            )
        )}
        {!searching && !results && (
          <div className="flex flex-col items-center gap-2 rounded-2xl border border-dashed p-8 text-center text-sm text-muted-foreground">
            <ShoppingBasket className="size-6" aria-hidden />Search for something you want to buy and save the best options to your list.
          </div>
        )}
      </section>
    </div>
  );
}
