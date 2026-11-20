"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState(""); const [password, setPassword] = useState(""); const [error, setError] = useState("");
  async function submit(event: FormEvent) {
    event.preventDefault(); setError("");
    const response = await fetch(`${API}/auth/login`, { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }) });
    if (!response.ok) { const body = await response.json().catch(() => ({})); setError(body.detail?.message ?? "Unable to sign in."); return; }
    router.push("/");
  }
  return <main className="auth-page"><form className="auth-card" onSubmit={submit}><div className="brand">LifeOS <span>AI</span></div><h1>Welcome back</h1><p>Sign in to continue to your assistant.</p><label>Email<input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label><label>Password<input type="password" required value={password} onChange={(e) => setPassword(e.target.value)} /></label>{error && <div className="error">{error}</div>}<button className="new-chat">Sign in</button><a href="/register">Create an account</a></form></main>;
}
