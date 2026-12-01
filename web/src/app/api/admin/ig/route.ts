import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";
import { authenticateRequest } from "@/lib/supabase";

export async function GET(req: NextRequest) {
  const auth = await authenticateRequest(req);
  if ("error" in auth) return NextResponse.json({ error: auth.error }, { status: auth.status });
  if (auth.profile?.role !== "admin") {
    return NextResponse.json({ error: "Admin role required" }, { status: 403 });
  }

  const { data } = await auth.admin
    .from("ig_accounts")
    .select("account_key, display_name, language, ig_user_id, token_expires_at, last_refreshed_at, auto_publish, music_mode, updated_at")
    .order("account_key");

  return NextResponse.json({ accounts: data || [] });
}

export async function POST(req: NextRequest) {
  const auth = await authenticateRequest(req);
  if ("error" in auth) return NextResponse.json({ error: auth.error }, { status: auth.status });
  if (auth.profile?.role !== "admin") {
    return NextResponse.json({ error: "Admin role required" }, { status: 403 });
  }

  const body = await req.json();
  const { account_key, ig_user_id, access_token, auto_publish, music_mode } = body;
  if (!account_key) {
    return NextResponse.json({ error: "account_key required" }, { status: 400 });
  }

  const updatePayload: Record<string, unknown> = {
    updated_at: new Date().toISOString(),
  };
  if (typeof ig_user_id === "string") updatePayload.ig_user_id = ig_user_id.trim();
  if (typeof access_token === "string" && access_token.trim()) {
    updatePayload.access_token = access_token.trim();
    // Default 60-day expiry window from save time so auto-refresh triggers cleanly
    updatePayload.token_expires_at = new Date(Date.now() + 55 * 86400 * 1000).toISOString();
  }
  if (typeof auto_publish === "boolean") updatePayload.auto_publish = auto_publish;
  if (typeof music_mode === "string") updatePayload.music_mode = music_mode;

  const { error } = await auth.admin
    .from("ig_accounts")
    .update(updatePayload)
    .eq("account_key", account_key);

  if (error) return NextResponse.json({ error: error.message }, { status: 400 });
  return NextResponse.json({ ok: true });
}
