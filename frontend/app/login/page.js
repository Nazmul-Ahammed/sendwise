"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Logo from "../../components/Logo";
import { api, setToken } from "../../lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const res = await api.login(email, password);
      setToken(res.token);
      window.localStorage.setItem("sw_user", JSON.stringify(res.user));
      router.push("/dashboard");
    } catch (err) {
      setError(err.message || "Login failed");
      setBusy(false);
    }
  }

  return (
    <div className="login-wrap">
      <div className="login-hero">
        <div className="brand-row">
          <Logo size={40} />
          <div>
            <div className="name">Send<span>wise</span></div>
            <div className="tag">AGENT OS</div>
          </div>
        </div>
        <div>
          <h2>Manage your email campaigns in one place.</h2>
          <p>Build audiences, draft emails and follow every send from your workspace.</p>
        </div>
      </div>
      <main className="login-form">
        <div className="login-card">
          <Logo size={40} />
          <h1>Sign in to Sendwise</h1>
          <p>Use your workspace account to continue.</p>
          <form onSubmit={submit} className="stack">
            <div className="field">
              <label htmlFor="login-email">Email</label>
              <input id="login-email" className="input" type="email" autoComplete="username"
                placeholder="you@company.com" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </div>
            <div className="field">
              <label htmlFor="login-password">Password</label>
              <input id="login-password" className="input" type="password" autoComplete="current-password"
                value={password} onChange={(e) => setPassword(e.target.value)} required />
            </div>
            {error && <div className="note n-warn" role="alert" style={{ marginTop: 0 }}>{error}</div>}
            <button className="btn btn-primary btn-lg" disabled={busy}>
              {busy ? "Signing in…" : "Sign in"}
            </button>
          </form>
        </div>
      </main>
    </div>
  );
}
