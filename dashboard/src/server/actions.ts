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
      "X-Admin-Email": session.user.email ?? "",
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

export async function blockReportedSender(formData: FormData): Promise<void> {
  const session = await auth();
  if (!session?.user?.email) throw new Error("Unauthorized");

  const rawId = formData.get("reportId");
  if (typeof rawId !== "string" || !/^\d{1,18}$/.test(rawId)) throw new Error("Invalid report id");

  const base = process.env.DASHBOARD_API_URL;
  const token = process.env.DASHBOARD_API_TOKEN;
  if (!base || !token) throw new Error("Dashboard API configuration is missing");

  const response = await fetch(new URL(`/admin/moderation/reports/${rawId}/block-sender`, base), {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`,
      "X-Admin-Email": session.user.email ?? "", Accept: "application/json" },
    cache: "no-store",
    signal: AbortSignal.timeout(8000)
  });
  if (!response.ok) throw new Error(`Report moderation failed: ${response.status}`);
  revalidatePath("/");
}

export async function setUserBlocked(formData: FormData): Promise<void> {
  const session = await auth();
  if (!session?.user?.email) throw new Error("Unauthorized");

  const rawId = formData.get("userId");
  const rawBlocked = formData.get("blocked");
  if (typeof rawId !== "string" || !/^\d{1,18}$/.test(rawId)) throw new Error("Invalid user id");
  if (rawBlocked !== "true" && rawBlocked !== "false") throw new Error("Invalid block state");

  const base = process.env.DASHBOARD_API_URL;
  const token = process.env.DASHBOARD_API_TOKEN;
  if (!base || !token) throw new Error("Dashboard API configuration is missing");

  const endpoint = rawBlocked === "true" ? "block" : "unblock";
  const response = await fetch(new URL(`/admin/users/${rawId}/${endpoint}`, base), {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`,
      "X-Admin-Email": session.user.email ?? "", Accept: "application/json" },
    cache: "no-store",
    signal: AbortSignal.timeout(8000)
  });
  if (!response.ok) throw new Error(`User moderation failed: ${response.status}`);
  revalidatePath("/");
}

export async function setChannelEnabled(formData: FormData): Promise<void> {
  const session = await auth();
  if (!session?.user?.email) throw new Error("Unauthorized");

  const rawId = formData.get("channelId");
  const rawEnabled = formData.get("enabled");
  if (typeof rawId !== "string" || !/^-?\d{1,19}$/.test(rawId) || rawId === "0") throw new Error("Invalid channel id");
  if (rawEnabled !== "true" && rawEnabled !== "false") throw new Error("Invalid channel state");

  const base = process.env.DASHBOARD_API_URL;
  const token = process.env.DASHBOARD_API_TOKEN;
  if (!base || !token) throw new Error("Dashboard API configuration is missing");

  const response = await fetch(new URL(`/admin/channels/${rawId}/status`, base), {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "X-Admin-Email": session.user.email ?? "",
      "Content-Type": "application/json",
      Accept: "application/json"
    },
    body: JSON.stringify({ enabled: rawEnabled === "true" }),
    cache: "no-store",
    signal: AbortSignal.timeout(8000)
  });
  if (!response.ok) throw new Error(`Channel settings update failed: ${response.status}`);
  revalidatePath("/");
}

export async function updateConversation(formData: FormData): Promise<void> {
  const session = await auth();
  if (!session?.user?.email) throw new Error("Unauthorized");

  const publicRef = formData.get("publicRef");
  const status = formData.get("status");
  const priority = formData.get("priority");
  const category = formData.get("category");
  if (typeof publicRef !== "string" || !/^RZ-[A-F0-9]{8}$/.test(publicRef)) throw new Error("Invalid conversation reference");
  if (status !== "open" && status !== "pending" && status !== "resolved" && status !== "closed") throw new Error("Invalid conversation status");
  if (priority !== "low" && priority !== "normal" && priority !== "high" && priority !== "urgent") throw new Error("Invalid conversation priority");
  if (typeof category !== "string" || category.trim().length < 1 || category.trim().length > 40) throw new Error("Invalid conversation category");

  const base = process.env.DASHBOARD_API_URL;
  const token = process.env.DASHBOARD_API_TOKEN;
  if (!base || !token) throw new Error("Dashboard API configuration is missing");

  const response = await fetch(new URL("/admin/conversations/" + publicRef + "/update", base), {
    method: "POST",
    headers: {
      Authorization: "Bearer " + token,
      "X-Admin-Email": session.user.email ?? "",
      "Content-Type": "application/json",
      Accept: "application/json"
    },
    body: JSON.stringify({ status, priority, category: category.trim() }),
    cache: "no-store",
    signal: AbortSignal.timeout(8000)
  });
  if (!response.ok) throw new Error("Conversation update failed: " + response.status);
  revalidatePath("/");
}

export async function assignConversation(formData: FormData): Promise<void> {
  const session = await auth();
  if (!session?.user?.email) throw new Error("Unauthorized");

  const publicRef = formData.get("publicRef");
  const adminId = formData.get("adminId");
  if (typeof publicRef !== "string" || !/^RZ-[A-F0-9]{8}$/.test(publicRef)) throw new Error("Invalid conversation reference");
  if (typeof adminId !== "string" || !/^\d{1,20}$/.test(adminId) || Number(adminId) < 1) throw new Error("Invalid admin id");

  const base = process.env.DASHBOARD_API_URL;
  const token = process.env.DASHBOARD_API_TOKEN;
  if (!base || !token) throw new Error("Dashboard API configuration is missing");

  const response = await fetch(new URL("/admin/conversations/" + publicRef + "/assign", base), {
    method: "POST",
    headers: {
      Authorization: "Bearer " + token,
      "X-Admin-Email": session.user.email ?? "",
      "Content-Type": "application/json",
      Accept: "application/json"
    },
    body: JSON.stringify({ admin_id: Number(adminId) }),
    cache: "no-store",
    signal: AbortSignal.timeout(8000)
  });
  if (!response.ok) throw new Error("Conversation assignment failed: " + response.status);
  revalidatePath("/");
}
