import { describe, expect, it } from "vitest";
import { checkDocumentUpload, cleanCitations, MAX_DOC_BYTES, splitFences, splitMarkers } from "@/lib/learning-mentor-text";

describe("splitFences", () => {
  it("separates prose from fenced code", () => {
    const b = splitFences("Intro\n```python\nprint(1)\n```\nAfter");
    expect(b).toEqual([{ type: "text", text: "Intro\n" }, { type: "code", lang: "python", code: "print(1)" }, { type: "text", text: "\nAfter" }]);
  });
  it("treats an unclosed fence as code", () => {
    expect(splitFences("```js\nlet a")).toEqual([{ type: "code", lang: "js", code: "let a" }]);
  });
  it("returns plain text untouched", () => expect(splitFences("hello")).toEqual([{ type: "text", text: "hello" }]));
});

describe("splitMarkers", () => {
  it("only valid markers become citations", () => {
    const p = splitMarkers("A [1] and B [7].", new Set([1]));
    expect(p.filter((x) => x.type === "cite")).toEqual([{ type: "cite", n: 1, label: "[1]" }]);
    expect(p.map((x) => (x.type === "text" ? x.text : x.label)).join("")).toBe("A [1] and B [7].");
  });
  it("leaves everything plain when there are no citations", () => {
    expect(splitMarkers("see [1]", new Set())).toEqual([{ type: "text", text: "see [1]" }]);
  });
});

describe("cleanCitations", () => {
  it("drops malformed entries", () => {
    expect(cleanCitations([{ n: 1, title: "T", snippet: "s" }, { title: "x" }, null, { n: "2" }])).toHaveLength(1);
    expect(cleanCitations(undefined)).toEqual([]);
  });
});

describe("checkDocumentUpload", () => {
  it("accepts text and markdown", () => {
    expect(checkDocumentUpload({ name: "Notes.MD", size: 10 })).toBeNull();
    expect(checkDocumentUpload({ name: "a.py", size: 10 })).toBeNull();
  });
  it("rejects PDF with an explanation", () => expect(checkDocumentUpload({ name: "a.pdf", size: 10 })).toMatch(/PDF is not supported/));
  it("rejects unknown, empty and oversized files", () => {
    expect(checkDocumentUpload({ name: "a.exe", size: 10 })).toMatch(/Only text/);
    expect(checkDocumentUpload({ name: "a.txt", size: 0 })).toMatch(/empty/);
    expect(checkDocumentUpload({ name: "a.txt", size: MAX_DOC_BYTES + 1 })).toMatch(/2 MB/);
  });
});
