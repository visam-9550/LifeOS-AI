import { apiJson } from "@/services/api-client";
import type { LoginValues, RegisterValues } from "@/schemas/auth";
import type { User, UserUpdate } from "@/types";

export async function login(values: LoginValues): Promise<User> {
  return (await apiJson<{ user: User }>("/auth/login", { method: "POST", body: values })).user;
}

export async function register(values: RegisterValues): Promise<User> {
  return (await apiJson<{ user: User }>("/auth/register", { method: "POST", body: values })).user;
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
