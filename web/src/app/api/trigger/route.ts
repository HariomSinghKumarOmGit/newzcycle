import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";
import type { SupabaseClient } from "@supabase/supabase-js";
import { authenticateRequest } from "@/lib/supabase";
import { getCloudWorkerUrl } from "@/lib/worker-url";

type LangQuotaCounts = {
  reel: number;
  post: number;
  carousel: number;
  twitter_reel: number;
  queued: number;
};

function getIstDayStartUtcIso(now = new Date()): string {
  const istMs = now.getTime() + (5 * 60 + 30) * 60_000;
  const d = new Date(istMs);
  const utcMidnightIstMs =
    Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate(), 0, 0, 0, 0) -
    (5 * 60 + 30) * 60_000;
  return new Date(utcMidnightIstMs).toISOString();
}

async function fetchSmartScheduleSummary(admin: SupabaseClient) {
  const emptyLang = (): LangQuotaCounts => ({ reel: 0, post: 0, carousel: 0, twitter_reel: 0, queued: 0 });
  const today: Record<"en" | "hi", LangQuotaCounts> = { en: emptyLang(), hi: emptyLang() };
  let lastScheduledSlot = "";
  let lastRunAt = "";
  let lastCarouselDate = "";

  try {
    const dayStartIso = getIstDayStartUtcIso();
    const [{ data: stateRow }, { data: pubRows }, { data: qRows }] = await Promise.all([
      admin.from("automation_state").select("value").eq("key", "scheduler_state").maybeSingle(),
      admin
        .from("publishing_queue")
        .select("language, format")
        .eq("status", "published")
        .gte("published_at", dayStartIso),
      admin.from("publishing_queue").select("language").eq("status", "approved"),
    ]);

    const val = (stateRow?.value || {}) as Record<string, unknown>;
    if (typeof val.last_scheduled_slot === "string") lastScheduledSlot = val.last_scheduled_slot;
    if (typeof val.last_run_at === "string") lastRunAt = val.last_run_at;
    if (typeof val.last_carousel_date === "string") lastCarouselDate = val.last_carousel_date;

    for (const row of (pubRows || []) as Array<{ language?: string; format?: string }>) {
      const lang = row.language === "hi" ? "hi" : row.language === "en" ? "en" : null;
      const fmt = row.format as keyof Omit<LangQuotaCounts, "queued"> | undefined;
      if (lang && fmt && fmt in today[lang]) {
        today[lang][fmt] += 1;
      }
    }
    for (const row of (qRows || []) as Array<{ language?: string }>) {
      const lang = row.language === "hi" ? "hi" : row.language === "en" ? "en" : null;
      if (lang) today[lang].queued += 1;
    }
  } catch {
    // Non-fatal if migration 003/004 hasn't been applied yet
  }

  return {
    last_scheduled_slot: lastScheduledSlot,
    last_run_at: lastRunAt,
    last_carousel_date: lastCarouselDate,
    quotas: { reel: 4, post: 2, carousel: 1, twitter_reel: 10 },
    today,
  };
}

export async function GET(req: NextRequest) {
  const auth = await authenticateRequest(req);
  if ("error" in auth) {
    return NextResponse.json({ error: auth.error }, { status: auth.status });
  }

  const smartSchedule = await fetchSmartScheduleSummary(auth.admin);

  const workerUrl = getCloudWorkerUrl();
  if (workerUrl) {
    try {
      const res = await fetch(`${workerUrl}/health`, {
        cache: "no-store",
        signal: AbortSignal.timeout(5000),
      });
      const data = await res.json().catch(() => null);
      return NextResponse.json({ ok: res.ok, dispatcher: "worker", worker_health: data, smart_schedule: smartSchedule });
    } catch (err) {
      return NextResponse.json({
        ok: false,
        dispatcher: "worker",
        error: err instanceof Error ? err.message : "Worker unreachable",
        smart_schedule: smartSchedule,
      });
    }
  }

  const ghRepo = process.env.GITHUB_REPO?.trim() || "HariomSinghKumarOmGit/newzcycle";
  const ghToken = process.env.GITHUB_TOKEN?.trim();
  if (ghRepo && ghToken) {
    try {
      const ghRes = await fetch(
        `https://api.github.com/repos/${ghRepo}/actions/workflows/autopilot.yml/runs?per_page=1`,
        {
          cache: "no-store",
          signal: AbortSignal.timeout(5000),
          headers: {
            Authorization: `Bearer ${ghToken}`,
            Accept: "application/vnd.github+json",
          },
        }
      );
      if (!ghRes.ok) {
        return NextResponse.json({
          ok: false,
          dispatcher: "github_actions",
          error: `GitHub API ${ghRes.status}`,
          smart_schedule: smartSchedule,
        });
      }
      const json = await ghRes.json();
      const run = json?.workflow_runs?.[0];
      return NextResponse.json({
        ok: true,
        dispatcher: "github_actions",
        smart_schedule: smartSchedule,
        github_run: run
          ? {
              id: run.id,
              status: run.status,
              conclusion: run.conclusion,
              html_url: run.html_url,
              created_at: run.created_at,
              updated_at: run.updated_at,
            }
          : null,
      });
    } catch (err) {
      return NextResponse.json({
        ok: false,
        dispatcher: "github_actions",
        error: err instanceof Error ? err.message : "GitHub API unreachable",
        smart_schedule: smartSchedule,
      });
    }
  }

  return NextResponse.json({
    ok: false,
    dispatcher: "none",
    error: "No worker or GitHub Actions configured",
    smart_schedule: smartSchedule,
  });
}

export async function POST(req: NextRequest) {
  const auth = await authenticateRequest(req);
  if ("error" in auth) {
    return NextResponse.json({ error: auth.error }, { status: auth.status });
  }

  const body = await req.json().catch(() => ({}));
  const lang = (body.lang as string) || "all";
  const count = Math.max(1, Math.min(8, Number(body.count ?? 2)));
  const publish = Boolean(body.publish ?? true);
  const template = (body.template as string) || "auto";
  const scheduled = Boolean(body.scheduled ?? false);
  const carousel =
    Boolean(body.carousel) ||
    template === "style1_carousel" ||
    template === "style2_carousel" ||
    template === "magazine_carousel" ||
    template === "classic_carousel";
  const languages = lang === "all" ? ["en", "hi"] : [lang];

  // Verify admin or explicit per-scraper access
  const isAdmin = auth.profile?.role === "admin";
  if (!isAdmin) {
    const requiredScrapers = languages.map((l) => `news_${l}`);
    const { data: perms } = await auth.admin
      .from("scraper_access")
      .select("scraper_id, can_run, can_publish")
      .eq("user_id", auth.user.id)
      .in("scraper_id", requiredScrapers);

    const allowed = new Set(
      (perms || []).filter((p) => p.can_run && (!publish || p.can_publish)).map((p) => p.scraper_id)
    );
    const missing = requiredScrapers.filter((id) => !allowed.has(id));
    if (missing.length > 0) {
      return NextResponse.json(
        { error: `Access denied for scraper(s): ${missing.join(", ")}` },
        { status: 403 }
      );
    }
  }

  const workerUrl = getCloudWorkerUrl();
  const workerSecret = process.env.WORKER_SECRET?.trim() || "";

  if (workerUrl) {
    const res = await fetch(`${workerUrl}/run-cycle`, {
      method: "POST",
      signal: AbortSignal.timeout(8000),
      headers: {
        "Content-Type": "application/json",
        ...(workerSecret ? { "X-Worker-Secret": workerSecret } : {}),
      },
      body: JSON.stringify({ languages, count, publish, template, carousel, scheduled }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      return NextResponse.json({ error: data.detail || "Worker request failed" }, { status: 502 });
    }
    return NextResponse.json({ ok: true, dispatcher: "worker", ...data });
  }

  const ghRepo = process.env.GITHUB_REPO?.trim() || "HariomSinghKumarOmGit/newzcycle";
  const ghToken = process.env.GITHUB_TOKEN?.trim();
  if (ghRepo && ghToken) {
    const ghRes = await fetch(
      `https://api.github.com/repos/${ghRepo}/actions/workflows/autopilot.yml/dispatches`,
      {
        method: "POST",
        signal: AbortSignal.timeout(8000),
        headers: {
          Authorization: `Bearer ${ghToken}`,
          Accept: "application/vnd.github+json",
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          ref: "main",
          inputs: { lang, count: String(count), publish: String(publish), template, scheduled: String(scheduled) },
        }),
      }
    );
    if (!ghRes.ok) {
      const txt = await ghRes.text();
      return NextResponse.json({ error: `GitHub dispatch failed: ${txt}` }, { status: 502 });
    }
    try {
      await auth.admin.from("pipeline_runs").insert({
        languages,
        processed_count: 0,
        error_count: 0,
        status: "running",
        details: { dispatcher: "github_actions", template, publish },
      });
    } catch {
      // Non-fatal if insert fails; GitHub Actions run is already dispatched
    }
    return NextResponse.json({ ok: true, dispatcher: "github_actions", status: "dispatched" });
  }

  return NextResponse.json(
    { error: "Configure WORKER_URL (Render/Railway) or GITHUB_REPO + GITHUB_TOKEN in Vercel env." },
    { status: 500 }
  );
}
