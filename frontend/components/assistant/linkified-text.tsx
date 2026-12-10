import { Fragment } from "react";
import Link from "next/link";
import { linkify } from "@/lib/linkify";

/** Chat text with web links (new tab) and links to saved research (in the app) made clickable. Everything else stays plain text. */
export function LinkifiedText({ text }: { text: string }) {
  return (
    <>
      {linkify(text).map((p, i) =>
        p.t === "url" ? (
          <a key={i} href={p.v} target="_blank" rel="noopener noreferrer nofollow" className="break-all text-gold-ink underline underline-offset-2 hover:no-underline">{p.v}</a>
        ) : p.t === "app" ? (
          <Link key={i} href={p.v} className="font-medium text-gold-ink underline underline-offset-2 hover:no-underline">Open the full report</Link>
        ) : <Fragment key={i}>{p.v}</Fragment>)}
    </>
  );
}
