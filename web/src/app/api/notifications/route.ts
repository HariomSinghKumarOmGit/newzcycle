import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";
import { authenticateRequest } from "@/lib/supabase";

export async function GET(req: NextRequest) {
  const auth = await authenticateRequest(req);
  if ("error" in auth) return NextResponse.json({ error: auth.error }, { status: auth.status });

  const isAdmin = auth.profile?.role === "admin";
  let query = auth.admin
    .from("notifications")
    .select("*")
    .order("created_at", { ascending: false })
    .limit(25);

  if (!isAdmin) {
    query = query.eq("recipient_user_id", auth.user.id);
  }

  const { data, error } = await query;
  if (error) return NextResponse.json({ error: error.message }, { status: 400 });
  return NextResponse.json({ notifications: data || [] });
}

export async function PATCH(req: NextRequest) {
  const auth = await authenticateRequest(req);
  if ("error" in auth) return NextResponse.json({ error: auth.error }, { status: auth.status });

  const body = await req.json();
  const { id, mark_all } = body as { id?: string; mark_all?: boolean };
  const isAdmin = auth.profile?.role === "admin";

  if (mark_all) {
    let query = auth.admin.from("notifications").update({ is_read: true }).eq("is_read", false);
    if (!isAdmin) query = query.eq("recipient_user_id", auth.user.id);
    const { error } = await query;
    if (error) return NextResponse.json({ error: error.message }, { status: 400 });
    return NextResponse.json({ ok: true });
  }

  if (id) {
    let query = auth.admin.from("notifications").update({ is_read: true }).eq("id", id);
    if (!isAdmin) query = query.eq("recipient_user_id", auth.user.id);
    const { error } = await query;
    if (error) return NextResponse.json({ error: error.message }, { status: 400 });
    return NextResponse.json({ ok: true });
  }

  return NextResponse.json({ error: "Provide id or mark_all" }, { status: 400 });
}
