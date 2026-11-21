import { describe, expect, it } from "vitest";
import { checkUpload, MAX_UPLOAD_BYTES } from "@/components/finance/statements-tab";

describe("checkUpload", () => {
  it("accepts a normal csv", () => expect(checkUpload({ name: "Jan.CSV", size: 1000 })).toBeNull());
  it("rejects other formats", () => expect(checkUpload({ name: "a.pdf", size: 10 })).toMatch(/CSV/));
  it("rejects empty and oversized files", () => {
    expect(checkUpload({ name: "a.csv", size: 0 })).toMatch(/empty/);
    expect(checkUpload({ name: "a.csv", size: MAX_UPLOAD_BYTES + 1 })).toMatch(/5 MB/);
  });
});
