import { describe, expect, it } from "vitest";
import { loginSchema, passwordChecks, passwordSchema, registerSchema } from "@/schemas/auth";
import { validateMessage } from "@/schemas/chat";

const valid = { full_name: "Ada Lovelace", email: "ada@example.com", password: "Str0ng!Passw0rd", confirm_password: "Str0ng!Passw0rd" };

describe("passwordSchema", () => {
  it("accepts a strong password", () => expect(passwordSchema.safeParse("Str0ng!Passw0rd").success).toBe(true));
  it.each([
    ["short", "Ab1!"],
    ["no uppercase", "lowercase1!lowercase"],
    ["no lowercase", "UPPERCASE1!UPPERCASE"],
    ["no digit", "NoDigits!NoDigits"],
    ["no symbol", "NoSymbols1NoSymbols"],
  ])("rejects %s", (_name, pw) => expect(passwordSchema.safeParse(pw).success).toBe(false));
  it("rejects > 128 chars", () => expect(passwordSchema.safeParse("Aa1!".repeat(40)).success).toBe(false));
  it("reports checklist state", () => {
    expect(passwordChecks("abc").every((c) => !c.ok)).toBe(true);
    expect(passwordChecks("Str0ng!Passw0rd").every((c) => c.ok)).toBe(true);
  });
});

describe("registerSchema", () => {
  it("accepts valid input", () => expect(registerSchema.safeParse(valid).success).toBe(true));
  it("flags mismatched confirmation on confirm_password", () => {
    const r = registerSchema.safeParse({ ...valid, confirm_password: "different" });
    expect(r.success).toBe(false);
    if (!r.success) expect(r.error.issues.find((i) => i.path[0] === "confirm_password")?.message).toBe("Passwords do not match");
  });
  it("rejects invalid email and short name", () => {
    expect(registerSchema.safeParse({ ...valid, email: "nope" }).success).toBe(false);
    expect(registerSchema.safeParse({ ...valid, full_name: "A" }).success).toBe(false);
  });
});

describe("loginSchema", () => {
  it("requires email and password", () => {
    expect(loginSchema.safeParse({ email: "", password: "", remember_me: false }).success).toBe(false);
    expect(loginSchema.safeParse({ email: "a@b.co", password: "x", remember_me: true }).success).toBe(true);
  });
});

describe("validateMessage", () => {
  it("trims and accepts", () => expect(validateMessage("  hi  ")).toEqual({ ok: true, value: "hi" }));
  it("rejects empty / whitespace", () => {
    expect(validateMessage("").ok).toBe(false);
    expect(validateMessage("   \n ").ok).toBe(false);
  });
  it("rejects over 8000 chars", () => expect(validateMessage("a".repeat(8001)).ok).toBe(false));
});
