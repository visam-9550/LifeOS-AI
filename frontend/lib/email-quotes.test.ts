import { describe, expect, it } from "vitest";
import { messageDomId, messageForEvidence } from "@/lib/email-quotes";

const messages = [
  { id: "m1", body_text: "Hello,\nI will send the report by Friday." },
  { id: "m2", body_text: "Thanks. Please confirm the budget." },
];

describe("messageForEvidence", () => {
  it("uses the server message id when it belongs to the thread", () => {
    expect(messageForEvidence({ quote: "anything", message_id: "m2" }, messages)).toBe("m2");
  });
  it("finds the quote in a body, ignoring whitespace and case", () => {
    expect(messageForEvidence({ quote: "send the   REPORT by friday", message_id: null }, messages)).toBe("m1");
    expect(messageForEvidence({ quote: "x", message_id: "unknown" }, [{ id: "m1", body_text: "x marks" }])).toBe("m1");
  });
  it("returns null for an unknown, empty or ambiguous quote", () => {
    expect(messageForEvidence({ quote: "not in mail", message_id: null }, messages)).toBeNull();
    expect(messageForEvidence({ quote: "", message_id: null }, messages)).toBeNull();
    expect(messageForEvidence({ quote: "the", message_id: null }, [{ id: "a", body_text: "the" }, { id: "b", body_text: "the" }])).toBeNull();
  });
});

describe("messageDomId", () => {
  it("makes a safe element id", () => {
    expect(messageDomId("a/b c")).toBe("mail-msg-a_b_c");
  });
});
