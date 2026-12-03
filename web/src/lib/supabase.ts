import { createClient, SupabaseClient } from "@supabase/supabase-js";

export function getBrowserSupabase(): SupabaseClient | null {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const anon =
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ||
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
  if (!url || !anon) return null;
  return createClient(url, anon);
}

export function getAdminSupabase(): SupabaseClient | null {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const serviceKey = process.env.SUPABASE_SERVICE_ROLE_KEY;
  if (!url || !serviceKey) return null;
  return createClient(url, serviceKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
}

export async function authenticateRequest(req: Request) {
  const admin = getAdminSupabase();
  if (!admin) return { error: "Supabase environment variables not configured", status: 500 as const };

  const authHeader = req.headers.get("authorization") || "";
  const token = authHeader.startsWith("Bearer ") ? authHeader.slice(7).trim() : "";
  if (!token) return { error: "Missing Bearer token", status: 401 as const };

  const { data: userData, error: userErr } = await admin.auth.getUser(token);
  if (userErr || !userData?.user) {
    const msg = userErr?.message || "Invalid session";
    if (/invalid api key/i.test(msg)) {
      return { error: "Server SUPABASE_SERVICE_ROLE_KEY is invalid", status: 500 as const };
    }
    return { error: `Invalid session: ${msg}`, status: 401 as const };
  }

  const { data: profile } = await admin
    .from("profiles")
    .select("*")
    .eq("id", userData.user.id)
    .single();

  return { admin, user: userData.user, profile };
}
