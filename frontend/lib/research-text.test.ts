import { describe, expect, it } from "vitest";
import { looksLikeUrl, parseBlocks, parseInline, reportAsText, splitOptions } from "@/lib/research-text";

describe("research text", () => {
  it("splits citations and bold text out of a sentence", () => {
    expect(parseInline("Costs fell **40%** in 2025 [2][3].")).toEqual([
      { t: "text", v: "Costs fell " }, { t: "bold", v: "40%" }, { t: "text", v: " in 2025 " }, { t: "cite", n: 2 }, { t: "cite", n: 3 }, { t: "text", v: "." },
    ]);
  });

  it("turns lines into paragraphs and bullet lists, dropping markdown heading marks", () => {
    const blocks = parseBlocks("## Intro\nFirst line\nsame paragraph [1].\n\n- one [2]\n• two\n3. three\nAfter list.");
    expect(blocks.map((b) => b.type)).toEqual(["p", "ul", "p"]);
    expect(blocks[0]).toEqual({ type: "p", parts: [{ t: "text", v: "Intro First line same paragraph " }, { t: "cite", n: 1 }, { t: "text", v: "." }] });
    expect(blocks[1].type === "ul" && blocks[1].items.length).toBe(3);
  });

  it("never produces markup from web text", () => {
    expect(parseInline("<img src=x onerror=alert(1)>")).toEqual([{ t: "text", v: "<img src=x onerror=alert(1)>" }]);
  });

  it("splits options the way people type them", () => {
    expect(splitOptions("Kindle Paperwhite vs Kobo Clara BW")).toEqual(["Kindle Paperwhite", "Kobo Clara BW"]);
    expect(splitOptions("Python, JavaScript; python\nGo")).toEqual(["Python", "JavaScript", "Go"]);
  });

  it("recognises links", () => {
    expect(looksLikeUrl(" https://example.com/a ")).toBe(true);
    expect(looksLikeUrl("example.com")).toBe(false);
  });

  it("copies a report as text with only the cited sources", () => {
    const text = reportAsText({
      title: "T", summary: "S [1].", key_points: ["K [1]"], sections: [{ heading: "H", body: "B" }], caveats: ["C"], comparison: null,
      sources: [{ n: 1, title: "One", url: "https://one.example", cited: true }, { n: 2, title: "Two", url: "https://two.example", cited: false }],
    });
    expect(text).toBe("T\n\nS [1].\n\nKey points\n- K [1]\n\nH\nB\n\nKeep in mind\n- C\n\nSources\n[1] One — https://one.example");
  });
});
