"use client";

import Link from "next/link";
import { useState } from "react";

import { apiUrl } from "@/lib/apiBase";
import { errorText } from "@/lib/session";

export default function Login() {
  const [email, setEmail] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "sent">("idle");
  const [err, setErr] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setState("sending");
    try {
      const res = await fetch(apiUrl("/api/auth/request-link"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email }),
      });
      if (!res.ok) {
        setErr(await errorText(res));
        setState("idle");
        return;
      }
      setState("sent");
    } catch {
      setErr("Couldn't reach the server. Try again.");
      setState("idle");
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-200 flex items-center justify-center px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
        <Link href="/about" className="text-sm font-bold text-emerald-400">Thrive Alpha</Link>
        <h1 className="mt-3 text-2xl font-bold">Sign in</h1>
        {state === "sent" ? (
          <p className="mt-3 text-sm leading-relaxed text-slate-300">
            Check <span className="font-semibold text-slate-100">{email}</span> for a sign-in link. It works once and expires in 20 minutes.
          </p>
        ) : (
          <form onSubmit={submit} className="mt-4 space-y-3">
            <p className="text-sm text-slate-400">No password. We email you a one-time link.</p>
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-base text-slate-100 outline-none focus:border-emerald-500"
            />
            {err && <p className="text-sm text-red-400">{err}</p>}
            <button
              type="submit"
              disabled={state === "sending"}
              className="w-full rounded-lg bg-emerald-500 px-4 py-2.5 font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-60"
            >
              {state === "sending" ? "Sending…" : "Email me a sign-in link"}
            </button>
          </form>
        )}
        <p className="mt-5 text-xs text-slate-500">Same calls for everyone. Education only, not personal advice.</p>
      </div>
    </div>
  );
}
