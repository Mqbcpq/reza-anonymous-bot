"use server";

import { auth } from "../../auth";
import { revalidatePath } from "next/cache";

export async function updateReportStatus(formData: FormData): Promise<void> {
  const session = await auth();
  if (!session?.user?.email) throw new Error("Unauthorized");

  const rawId = formData.get("reportId");
  const rawStatus = formData.get("status");
  if (typeof rawId !== "string" || !/^\d{1,18}$/.test(rawId)) throw new Error("Invalid report id");
  if (rawStatus !== "reviewed" && rawStatus !== "dismissed") throw new Error("Invalid report status");

  const base = process.env.DASHBOARD_API_URL;
  const token = process.env.DASHBOARD_API_TOKEN;
  if (!base || !token) throw new Error("Dashboard API configuration is missing");

  const response = await fetch(new URL(`/admin/moderation/reports/${rawId}/status`, base), {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      Accept: "application/json"
    },
    body: JSON.stringify({ status: rawStatus }),
    cache: "no-store",
    signal: AbortSignal.timeout(8000)
  });
  if (!response.ok) throw new Error(`Moderation update failed: ${response.status}`);
  revalidatePath("/");
}
