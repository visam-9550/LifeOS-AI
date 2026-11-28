import { describe, expect, it } from "vitest";
import { avatarHue, cleanBody, fullDate, initials, listDate, looksLikeHtml, preview, senderName, shortUrl, splitBody, tokenize } from "@/lib/email-body";

describe("cleanBody", () => {
  it("turns HTML source into text instead of showing the tags", () => {
    const html = "<html><head><style>p{color:red}</style></head><body><div>Dear customer,</div><p>Your <b>order</b> shipped.</p><ul><li>One</li><li>Two</li></ul><script>alert(1)</script></body></html>";
    expect(looksLikeHtml(html)).toBe(true);
    const out = cleanBody(html);
    expect(out).not.toMatch(/[<>]|alert|color:red/);
    expect(out).toContain("Dear customer,");
    expect(out).toContain("Your order shipped.");
    expect(out).toContain("- One");
  });
  it("keeps the address of a link in converted HTML, but only for http(s)", () => {
    const out = cleanBody('<div><a href="https://store.example/sale">Shop now</a> <a href="javascript:alert(1)">bad</a><br><p>x</p></div>');
    expect(out).toContain("Shop now (https://store.example/sale)");
    expect(out).not.toContain("javascript");
  });
  it("removes invisible padding and collapses blank lines, leaving normal text alone", () => {
    expect(cleanBody("Hi‌‌͏ there !\n\n\n\n\nBye")).toBe("Hi there !\n\nBye");
    expect(cleanBody("Is 3 < 5? Yes, and 7 > 2.")).toBe("Is 3 < 5? Yes, and 7 > 2.");
  });
});

describe("splitBody", () => {
  it("separates the message from its quoted history, keeping the lead-in with the quote", () => {
    const blocks = splitBody("Thanks, agreed.\n\nOn Mon, Nov 24, 2026 at 9:00 AM Sam <sam@example.com> wrote:\n> Can we meet?\n> Soon.");
    expect(blocks.map((b) => b.kind)).toEqual(["text", "quote"]);
    expect(blocks[0].text).toBe("Thanks, agreed.");
    expect(blocks[1].text).toContain("Can we meet?");
    expect(blocks[1].text).toContain("wrote:");
  });
  it("shows a body that is entirely quoted instead of hiding everything", () => {
    expect(splitBody("> only quoted").map((b) => b.kind)).toEqual(["quote"]);
    expect(splitBody("plain text").map((b) => b.kind)).toEqual(["text"]);
  });
});

describe("tokenize", () => {
  it("links http(s) addresses only, without trailing punctuation", () => {
    expect(tokenize("See https://example.com/a?b=1, or javascript:alert(1) and ftp://x.test.")).toEqual([
      { kind: "text", text: "See " }, { kind: "link", text: "https://example.com/a?b=1", href: "https://example.com/a?b=1" },
      { kind: "text", text: ", or javascript:alert(1) and ftp://x.test." },
    ]);
  });
  it("shortens long addresses for display only", () => {
    expect(shortUrl("https://example.com/")).toBe("example.com");
    expect(shortUrl(`https://example.com/${"a".repeat(100)}`, 30)).toHaveLength(30);
  });
});

describe("people and dates", () => {
  it("names and initials follow Gmail", () => {
    expect(senderName({ email: "bob@example.com", name: "Bob Marley" })).toBe("Bob Marley");
    expect(senderName({ email: "bob@example.com", name: null })).toBe("bob");
    expect(initials({ email: "x@y.com", name: "Bob Marley" })).toBe("BM");
    expect(initials({ email: "bob@example.com", name: null })).toBe("B");
    expect(initials(null)).toBe("?");
    expect(avatarHue("a@b.com")).toBe(avatarHue("a@b.com"));
  });
  it("list dates: time today, month and day this year, short date before", () => {
    const now = new Date(2026, 10, 25, 15, 0);
    expect(listDate(new Date(2026, 10, 25, 9, 36).toISOString(), now)).toMatch(/9:36/);
    expect(listDate(new Date(2026, 10, 20, 9, 36).toISOString(), now)).toMatch(/Nov/);
    expect(listDate(new Date(2025, 2, 3).toISOString(), now)).toMatch(/25/);
    expect(listDate(null, now)).toBe("");
    expect(fullDate(new Date(2026, 10, 23, 9, 36).toISOString(), now)).toContain("(2 days ago)");
  });
  it("previews skip quoted history", () => {
    expect(preview("Hello there\n> old stuff\nsecond line")).toBe("Hello there second line");
  });
});
