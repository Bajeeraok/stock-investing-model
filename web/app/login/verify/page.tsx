"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { apiUrl } from "@/lib/apiBase";
import { errorText, setSession } from "@/lib/session";

export default function Verify() {
  const [err, setErr] = useState<string | null>(null);
  const ran = useRef(false);
  useEffect(() => {
    if (ran.current) return;
    ran.current = true;
    const token = new URLSearchParams(window.location.search).get("token") || "";
    window.history.replaceState(null, "", "/login/verify");
    fetch(apiUrl("/api/auth/verify"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token }),
    })
      .then(async (res) => {
        if (!res.ok) return setErr(await errorText(res));
        const j = await res.json();
        setSession(j.session);
        window.location.replace("/account");
      })
      .catch(() => setErr("Couldn't reach the server. Try again."));
  }, []);
  return (
    <div className="min-h-screen bg-slate-950 text-slate-200 flex items-center justify-center px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-800 bg-slate-900/60 p-6 text-sm">
        {err ? (
          <>
            <p className="text-red-400">{err}</p>
            <Link href="/login" className="mt-3 inline-block font-semibold text-emerald-400">Get a new link</Link>
          </>
        ) : (
          <p className="text-slate-300">Signing you in…</p>
        )}
      </div>
    </div>
  );
}
