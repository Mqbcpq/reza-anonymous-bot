import { auth } from "../../../../../auth";

export async function GET(): Promise<Response> {
  const session = await auth();
  if (!session?.user?.email) return new Response("Unauthorized", { status: 401 });

  const base = process.env.DASHBOARD_API_URL;
  const token = process.env.DASHBOARD_API_TOKEN;
  if (!base || !token) return new Response("Admin API is not configured", { status: 503 });

  const upstream = await fetch(new URL("/admin/conversations/export.csv", base), {
    headers: { Authorization: "Bearer " + token, "X-Admin-Email": session.user.email ?? "", Accept: "text/csv" },
    cache: "no-store",
    signal: AbortSignal.timeout(15000)
  });
  if (!upstream.ok) return new Response("CSV export is unavailable", { status: upstream.status });
  const body = await upstream.arrayBuffer();
  return new Response(body, {
    status: 200,
    headers: {
      "Content-Type": "text/csv; charset=utf-8",
      "Content-Disposition": 'attachment; filename="conversations.csv"',
      "Cache-Control": "no-store"
    }
  });
}
