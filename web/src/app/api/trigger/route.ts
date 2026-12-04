import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";
import { authenticateRequest } from "@/lib/supabase";

export async function GET(req: NextRequest) {
  const auth = await authenticateRequest(req);
  if ("error" in auth) {
    return NextResponse.json({ error: auth.error }, { status: auth.status });
  }

  const workerUrl = process.env.WORKER_URL?.trim().replace(/\/+$/, "");
  if (workerUrl) {
    try {
      const res = await fetch(`${workerUrl}/health`, {
        cache: "no-store",
        signal: AbortSignal.timeout(5000),
      });
      const data = await res.json().catch(() => null);
      return NextResponse.json({ ok: res.ok, dispatcher: "worker", worker_health: data });
    } catch (err) {
      return NextResponse.json({
        ok: false,
        dispatcher: "worker",
        error: err instanceof Error ? err.message : "Worker unreachable",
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
        return NextResponse.json({ ok: false, dispatcher: "github_actions", error: `GitHub API ${ghRes.status}` });
      }
      const json = await ghRes.json();
      const run = json?.workflow_runs?.[0];
      return NextResponse.json({
        ok: true,
        dispatcher: "github_actions",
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
      });
    }
  }

  return NextResponse.json({ ok: false, dispatcher: "none", error: "No worker or GitHub Actions configured" });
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

  const workerUrl = process.env.WORKER_URL?.trim().replace(/\/+$/, "");
  const workerSecret = process.env.WORKER_SECRET?.trim() || "";

  if (workerUrl) {
    const res = await fetch(`${workerUrl}/run-cycle`, {
      method: "POST",
      signal: AbortSignal.timeout(8000),
      headers: {
        "Content-Type": "application/json",
        ...(workerSecret ? { "X-Worker-Secret": workerSecret } : {}),
      },
      body: JSON.stringify({ languages, count, publish, template, carousel }),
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
          inputs: { lang, count: String(count), publish: String(publish), template },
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
