import { apiJson } from "@/services/api-client";
import type { LoginValues, RegisterValues } from "@/schemas/auth";
import type { User, UserUpdate } from "@/types";

export async function login(values: LoginValues): Promise<User> {
  return (await apiJson<{ user: User }>("/auth/login", { method: "POST", body: values })).user;
}

/** The browser's IANA timezone ("Asia/Kolkata"), or undefined when it can't be read. */
export function browserTimeZone(): string | undefined {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || undefined;
  } catch {
    return undefined;
  }
}

export async function register(values: RegisterValues): Promise<User> {
  return (await apiJson<{ user: User }>("/auth/register", { method: "POST", body: { ...values, timezone: browserTimeZone() } })).user;
}

export function logout(): Promise<void> {
  return apiJson<void>("/auth/logout", { method: "POST" });
}

export function getMe(): Promise<User> {
  return apiJson<User>("/auth/me");
}

export function updateMe(patch: UserUpdate): Promise<User> {
  return apiJson<User>("/users/me", { method: "PATCH", body: patch });
}
