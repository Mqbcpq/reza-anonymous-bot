import "server-only";
import { auth } from "../../auth";

const allowed = new Set(["overview", "users", "moderation/reports", "audit", "market/summary", "channels", "conversations", "analytics", "feedback", "scheduled-announcements", "health", "polls", "admins", "me", "automation"]);

export async function getAdminData<T>(endpoint: string, query?: URLSearchParams): Promise<T | null> {
  const session = await auth();
  if (!session?.user?.email) return null;
  if (!allowed.has(endpoint)) throw new Error("Unsupported admin endpoint");

  const base = process.env.DASHBOARD_API_URL;
  const token = process.env.DASHBOARD_API_TOKEN;
  if (!base || !token) throw new Error("Dashboard API server configuration is missing");

  const url = new URL("/admin/" + endpoint, base);
  query?.forEach((value, key) => url.searchParams.set(key, value));
  const response = await fetch(url, {
    headers: { Authorization: `Bearer ${token}`, "X-Admin-Email": session.user.email ?? "", Accept: "application/json" },
    cache: "no-store",
    signal: AbortSignal.timeout(8000)
  });
  if (!response.ok) throw new Error(`Admin API returned ${response.status}`);
  return response.json() as Promise<T>;
}