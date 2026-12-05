import crypto from "node:crypto";
import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";
import { getAdminSupabase } from "@/lib/supabase";
import { getCloudWorkerUrl } from "@/lib/worker-url";

function secretsMatch(provided: string, expected: string): boolean {
  const a = Buffer.from(provided);
  const b = Buffer.from(expected);
  if (a.length !== b.length) return false;
  return crypto.timingSafeEqual(a, b);
}

function getAlignedIstSlot(
  startHour: number,
  endHour: number,
  intervalHours: number,
  now = new Date()
): { slot: string; istHour: number } {
  // IST = UTC+05:30; +5m absorbs small pre-slot trigger jitter without shifting delayed runs into next slot
  const istAlignedMs = now.getTime() + (5 * 60 + 30 + 5) * 60_000;
  const d = new Date(istAlignedMs);
  const yyyy = d.getUTCFullYear();
  const mm = String(d.getUTCMonth() + 1).padStart(2, "0");
  const dd = String(d.getUTCDate()).padStart(2, "0");
  const istHour = d.getUTCHours();
  const step = Math.max(1, intervalHours);
  const clamped = Math.max(startHour, Math.min(endHour, istHour));
  const bucketHour =
    istHour < 4
      ? istHour
      : startHour + Math.floor((clamped - startHour) / step) * step;
  const hh = String(bucketHour).padStart(2, "0");
  return { slot: `${yyyy}-${mm}-${dd}-${hh}`, istHour };
}

function isQuietIstHour(hour: number): boolean {
  return hour >= 0 && hour < 4;
}

function isWithinSmartSlot(hour: number, startHour: number, endHour: number, intervalHours: number): boolean {
  if (isQuietIstHour(hour)) return false;
  if (hour < startHour || hour > endHour) return false;
  const step = Math.max(1, intervalHours);
  return (hour - startHour) % step === 0;
}

async function handleCron(req: NextRequest) {
  const expectedSecret = (process.env.CRON_SECRET || process.env.WORKER_SECRET || "").trim();
  if (!expectedSecret) {
    return NextResponse.json(
      { error: "Configure CRON_SECRET or WORKER_SECRET in Vercel environment variables." },
      { status: 500 }
    );
  }

  const authHeader = req.headers.get("authorization") || "";
  const bearerToken = authHeader.startsWith("Bearer ") ? authHeader.slice(7).trim() : "";
  const querySecret = req.nextUrl.searchParams.get("secret")?.trim() || "";
  const providedSecret = bearerToken || querySecret;

  if (!providedSecret || !secretsMatch(providedSecret, expectedSecret)) {
    return NextResponse.json({ error: "Unauthorized cron request" }, { status: 401 });
  }

  const force = req.nextUrl.searchParams.get("force") === "true";
  const startHour = Number(process.env.SCHEDULE_START_HOUR ?? 4);
  const endHour = Number(process.env.SCHEDULE_END_HOUR ?? 22);
  const intervalHours = Math.max(1, Number(process.env.SCHEDULE_INTERVAL_HOURS ?? 2));
  const { slot, istHour } = getAlignedIstSlot(startHour, endHour, intervalHours);

  if (!force && !isWithinSmartSlot(istHour, startHour, endHour, intervalHours)) {
    const reason = isQuietIstHour(istHour)
      ? "Quiet hours (12:00 AM-4:00 AM IST)"
      : `Outside ${startHour}:00-${endHour}:00 every-${intervalHours}h IST Smart Scheduler slot`;
    return NextResponse.json({
      ok: true,
      skipped: true,
      reason,
      slot,
      ist_hour: istHour,
    });
  }

  const admin = getAdminSupabase();
  if (admin && !force) {
    try {
      const { data: stateRow } = await admin
        .from("automation_state")
        .select("value")
        .eq("key", "scheduler_state")
        .maybeSingle();
      const lastSlot = (stateRow?.value as { last_scheduled_slot?: string } | null)?.last_scheduled_slot;
      if (lastSlot === slot) {
        return NextResponse.json({
          ok: true,
          skipped: true,
          reason: "Scheduled slot already completed",
          slot,
        });
      }

      const recentCutoff = new Date(Date.now() - 20 * 60_000).toISOString();
      const { data: activeRuns } = await admin
        .from("pipeline_runs")
        .select("id")
        .eq("status", "running")
        .gte("started_at", recentCutoff)
        .limit(1);
      if (activeRuns && activeRuns.length > 0) {
        return NextResponse.json({
          ok: true,
          skipped: true,
          reason: "Pipeline run already in progress",
          slot,
          run_id: activeRuns[0].id,
        });
      }
    } catch {
      // Non-fatal: continue dispatching if state tables haven't been migrated yet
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
      body: JSON.stringify({
        languages: ["en", "hi"],
        count: 2,
        publish: true,
        template: "auto",
        scheduled: !force,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      return NextResponse.json({ error: data.detail || "Worker request failed" }, { status: 502 });
    }
    return NextResponse.json({ ok: true, dispatcher: "worker", slot, ...data });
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
          inputs: {
            lang: "all",
            count: "2",
            publish: "true",
            template: "auto",
            scheduled: force ? "false" : "true",
          },
        }),
      }
    );
    if (!ghRes.ok) {
      const txt = await ghRes.text();
      return NextResponse.json({ error: `GitHub dispatch failed: ${txt}` }, { status: 502 });
    }
    if (admin) {
      try {
        await admin.from("pipeline_runs").insert({
          languages: ["en", "hi"],
          processed_count: 0,
          error_count: 0,
          status: "running",
          details: { dispatcher: "github_actions_cron", slot, template: "auto", publish: true },
        });
      } catch {
        // Non-fatal
      }
    }
    return NextResponse.json({ ok: true, dispatcher: "github_actions", status: "dispatched", slot });
  }

  return NextResponse.json(
    { error: "Configure WORKER_URL or GITHUB_REPO + GITHUB_TOKEN in Vercel env." },
    { status: 500 }
  );
}

export async function GET(req: NextRequest) {
  return handleCron(req);
}

export async function POST(req: NextRequest) {
  return handleCron(req);
}
