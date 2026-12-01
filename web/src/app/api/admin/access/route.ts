import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";
import { authenticateRequest } from "@/lib/supabase";

export async function GET(req: NextRequest) {
  const auth = await authenticateRequest(req);
  if ("error" in auth) return NextResponse.json({ error: auth.error }, { status: auth.status });
  if (auth.profile?.role !== "admin") {
    return NextResponse.json({ error: "Admin role required" }, { status: 403 });
  }

  const [{ data: users }, { data: scrapers }, { data: access }] = await Promise.all([
    auth.admin.from("profiles").select("id, email, full_name, role, created_at").order("created_at"),
    auth.admin.from("scrapers").select("*").order("id"),
    auth.admin.from("scraper_access").select("*"),
  ]);

  return NextResponse.json({ users: users || [], scrapers: scrapers || [], access: access || [] });
}

export async function POST(req: NextRequest) {
  const auth = await authenticateRequest(req);
  if ("error" in auth) return NextResponse.json({ error: auth.error }, { status: auth.status });
  if (auth.profile?.role !== "admin") {
    return NextResponse.json({ error: "Admin role required" }, { status: 403 });
  }

  const body = await req.json();
  const { action, user_id, scraper_id, can_run, can_publish, role } = body;

  if (action === "set_role" && user_id && role) {
    const { error } = await auth.admin.from("profiles").update({ role }).eq("id", user_id);
    if (error) return NextResponse.json({ error: error.message }, { status: 400 });
    return NextResponse.json({ ok: true });
  }

  if (action === "grant" && user_id && scraper_id) {
    const { error } = await auth.admin.from("scraper_access").upsert(
      { user_id, scraper_id, can_run: Boolean(can_run ?? true), can_publish: Boolean(can_publish ?? false) },
      { onConflict: "user_id,scraper_id" }
    );
    if (error) return NextResponse.json({ error: error.message }, { status: 400 });
    return NextResponse.json({ ok: true });
  }

  if (action === "revoke" && user_id && scraper_id) {
    const { error } = await auth.admin
      .from("scraper_access")
      .delete()
      .eq("user_id", user_id)
      .eq("scraper_id", scraper_id);
    if (error) return NextResponse.json({ error: error.message }, { status: 400 });
    return NextResponse.json({ ok: true });
  }

  return NextResponse.json({ error: "Invalid admin access payload" }, { status: 400 });
}
