"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export default function RegisterPage() {
  const router = useRouter(); const [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setError(""); const form = new FormData(event.currentTarget);
    const response = await fetch(`${API}/auth/register`, { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ full_name: form.get("full_name"), email: form.get("email"), password: form.get("password"), confirm_password: form.get("confirm_password") }) });
    if (!response.ok) { const body = await response.json().catch(() => ({})); setError(body.detail?.message ?? "Unable to create account."); return; } router.push("/");
  }
  return <main className="auth-page"><form className="auth-card" onSubmit={submit}><div className="brand">LifeOS <span>AI</span></div><h1>Create your workspace</h1><label>Full name<input name="full_name" required minLength={2} /></label><label>Email<input name="email" type="email" required /></label><label>Password<input name="password" type="password" required minLength={12} /></label><label>Confirm password<input name="confirm_password" type="password" required minLength={12} /></label>{error && <div className="error">{error}</div>}<button className="new-chat">Create account</button><a href="/login">Already have an account?</a></form></main>;
}
