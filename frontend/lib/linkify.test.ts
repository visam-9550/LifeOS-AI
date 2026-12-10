import { describe, expect, it } from "vitest";
import { linkify } from "@/lib/linkify";

describe("linkify", () => {
  it("finds web links without swallowing trailing punctuation", () => {
    expect(linkify("See https://a.example/x?y=1. And (https://b.example/z).")).toEqual([
      { t: "text", v: "See " }, { t: "url", v: "https://a.example/x?y=1" }, { t: "text", v: ". And (" }, { t: "url", v: "https://b.example/z" }, { t: "text", v: ")." },
    ]);
  });

  it("keeps brackets that belong to the URL", () => {
    expect(linkify("https://en.wikipedia.org/wiki/Mercury_(planet)")).toEqual([{ t: "url", v: "https://en.wikipedia.org/wiki/Mercury_(planet)" }]);
  });

  it("finds links to saved research", () => {
    expect(linkify("Full report: /research/6b0c2fea21455813b2e56226")).toEqual([
      { t: "text", v: "Full report: " }, { t: "app", v: "/research/6b0c2fea21455813b2e56226" },
    ]);
  });

  it("leaves text without links alone", () => {
    expect(linkify("No links here.")).toEqual([{ t: "text", v: "No links here." }]);
  });
});
