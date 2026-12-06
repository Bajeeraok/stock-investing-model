import { apiUrl } from "@/lib/apiBase";

const KEY = "ta_session";

export type AccountUser = {
  email: string;
  watchlist: string[];
  holdings: { ticker: string; shares?: number; cost_basis?: number }[];
  email_brief: boolean;
};

export function getSession(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function setSession(token: string | null): void {
  try {
    if (token) window.localStorage.setItem(KEY, token);
    else window.localStorage.removeItem(KEY);
  } catch {
    /* private mode */
  }
}

/** fetch() with the signed-in user's bearer token; clears the session on 401. */
export async function authFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const token = getSession();
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const res = await fetch(apiUrl(path), { ...init, headers, cache: "no-store" });
  if (res.status === 401) setSession(null);
  return res;
}

export async function errorText(res: Response): Promise<string> {
  try {
    const j = await res.json();
    return typeof j?.detail === "string" ? j.detail : "Something went wrong. Try again.";
  } catch {
    return "Something went wrong. Try again.";
  }
}
