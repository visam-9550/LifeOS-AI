/** Finds web links and in-app research links (/research/<id>) in plain chat text so they can be rendered as links. */
export type LinkPart = { t: "text"; v: string } | { t: "url"; v: string } | { t: "app"; v: string };

const LINK = /(https?:\/\/[^\s<>"]+)|(\/research\/[0-9a-f]{24})\b/gi;
const TRAILING = /[.,;:!?)\]'"]+$/;

export function linkify(text: string): LinkPart[] {
  const out: LinkPart[] = [];
  let last = 0;
  for (const m of text.matchAll(LINK)) {
    let link = m[0];
    let end = m.index! + link.length;
    if (m[1]) {
      // "(see https://x.org/a)." -> the link stops before the closing punctuation, unless the URL itself opened the bracket
      const trail = link.match(TRAILING)?.[0] ?? "";
      let keep = trail.length;
      if (trail.startsWith(")") && link.includes("(")) keep = 0;
      link = link.slice(0, link.length - keep);
      end -= keep;
    }
    if (m.index! > last) out.push({ t: "text", v: text.slice(last, m.index) });
    out.push({ t: m[1] ? "url" : "app", v: link });
    last = end;
  }
  if (last < text.length) out.push({ t: "text", v: text.slice(last) });
  return out;
}
