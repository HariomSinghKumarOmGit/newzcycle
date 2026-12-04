"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { getBrowserSupabase } from "@/lib/supabase";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Flame,
  Image as ImageIcon,
  LogOut,
  Music,
  Play,
  RefreshCw,
  Shield,
  Sparkles,
  Users,
} from "lucide-react";

const UI_AUTOPILOT_ENABLED_KEY = "ignews_ui_autopilot_enabled";
const UI_AUTOPILOT_LAST_SLOT_KEY = "ignews_ui_autopilot_last_slot";

function getIstSlotInfo(now = new Date()): {
  slot: string;
  istHour: number;
  istMinute: number;
  inWindow: boolean;
  nextRunLabel: string;
} {
  // IST = UTC + 05:30
  const istMs = now.getTime() + (5 * 60 + 30) * 60_000;
  const d = new Date(istMs);
  const yyyy = d.getUTCFullYear();
  const mm = String(d.getUTCMonth() + 1).padStart(2, "0");
  const dd = String(d.getUTCDate()).padStart(2, "0");
  const istHour = d.getUTCHours();
  const istMinute = d.getUTCMinutes();
  const hh = String(istHour).padStart(2, "0");
  const slot = `${yyyy}-${mm}-${dd}-${hh}`;
  // Active window: 4:00 AM through 00:00 AM (hours 4..23 and 0; quiet hours 1, 2, 3)
  const inWindow = istHour >= 4 || istHour === 0;
  const nextHour = istHour >= 1 && istHour < 4 ? 4 : (istHour + 1) % 24;
  const nextRunLabel = `${String(nextHour).padStart(2, "0")}:00 IST`;
  return { slot, istHour, istMinute, inWindow, nextRunLabel };
}

type Profile = { id: string; email: string; full_name: string; role: "admin" | "editor" | "viewer" };
type Story = {
  id: string;
  story_id: string;
  language: "en" | "hi";
  title: string;
  summary: string;
  url: string;
  primary_source: string;
  image_url: string;
  psychology_score: number;
  psychology_tags: string[];
  age_label: string;
};
type GeneratedPost = {
  id: string;
  story_id: string;
  language: "en" | "hi";
  template_name: string;
  pillar: string;
  kicker: string;
  headline_top: string;
  headline_highlight: string;
  subheadline: string;
  debate_cta: string;
  caption: string;
  ai_provider: string;
  character_provider: string;
  source_image_url: string;
  music_track: string;
  post_image_url: string;
  reel_video_url: string;
  status: string;
  created_at: string;
};
type IgAccount = {
  account_key: string;
  display_name: string;
  language: string;
  ig_user_id: string;
  token_expires_at: string | null;
  last_refreshed_at: string | null;
  auto_publish: boolean;
  music_mode: string;
};
type PipelineRun = {
  id: string;
  started_at: string;
  finished_at: string | null;
  processed_count: number;
  error_count: number;
  status: string;
};
type GitHubRunStatus = {
  id: number;
  status: string;
  conclusion: string | null;
  html_url: string;
  created_at: string;
  updated_at: string;
};
type AccessRow = { user_id: string; scraper_id: string; can_run: boolean; can_publish: boolean };
type NotificationItem = {
  id: string;
  severity: "info" | "warning" | "error" | "critical";
  title: string;
  message: string;
  language: string | null;
  consecutive_errors: number;
  is_read: boolean;
  created_at: string;
};

export default function DashboardPage() {
  const supabase = useMemo(() => getBrowserSupabase(), []);

  const [sessionToken, setSessionToken] = useState<string>("");
  const [profile, setProfile] = useState<Profile | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authMode, setAuthMode] = useState<"signin" | "signup">("signin");
  const [authMsg, setAuthMsg] = useState("");

  const [tab, setTab] = useState<"posts" | "stories" | "admin">("posts");
  const [langFilter, setLangFilter] = useState<"all" | "en" | "hi">("all");
  const [triggerTemplate, setTriggerTemplate] = useState<string>("auto");
  const [stories, setStories] = useState<Story[]>([]);
  const [posts, setPosts] = useState<GeneratedPost[]>([]);
  const [runs, setRuns] = useState<PipelineRun[]>([]);
  const [users, setUsers] = useState<Profile[]>([]);
  const [scrapers, setScrapers] = useState<{ id: string; name: string; language: string }[]>([]);
  const [accessRows, setAccessRows] = useState<AccessRow[]>([]);
  const [igAccounts, setIgAccounts] = useState<IgAccount[]>([]);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [tokenInputs, setTokenInputs] = useState<Record<string, { uid: string; token: string }>>({});

  const [busy, setBusy] = useState(false);
  const [statusBanner, setStatusBanner] = useState("");
  const [autoSync, setAutoSync] = useState(true);
  const [lastSyncedAt, setLastSyncedAt] = useState<string>("");
  const [recentTriggerUntil, setRecentTriggerUntil] = useState<number>(0);
  const [showStatus, setShowStatus] = useState(false);
  const [githubRun, setGithubRun] = useState<GitHubRunStatus | null>(null);
  const [dispatcherType, setDispatcherType] = useState<string>("");
  const [uiAutoPilot, setUiAutoPilot] = useState<boolean>(true);
  const [lastAutoSlot, setLastAutoSlot] = useState<string>("");
  const [istClock, setIstClock] = useState(() => getIstSlotInfo());
  const fetchingRef = useRef(false);
  const lastAdminSyncRef = useRef<number>(0);
  const lastAutoAttemptMsRef = useRef<number>(0);
  const refreshPromiseRef = useRef<Promise<{ token: string; transientError: boolean }> | null>(null);

  const refreshSessionSingle = useCallback(async (): Promise<{ token: string; transientError: boolean }> => {
    if (!supabase) return { token: "", transientError: false };
    if (refreshPromiseRef.current) return refreshPromiseRef.current;

    const p = (async () => {
      try {
        const { data, error } = await supabase.auth.refreshSession();
        if (data.session?.access_token) {
          setSessionToken(data.session.access_token);
          return { token: data.session.access_token, transientError: false };
        }
        const isNetworkErr =
          (typeof navigator !== "undefined" && !navigator.onLine) ||
          error?.name === "AuthRetryableFetchError" ||
          error?.status === 0 ||
          /fetch|network|timeout/i.test(error?.message || "");
        if (isNetworkErr) {
          return { token: "", transientError: true };
        }
        setSessionToken("");
        setProfile(null);
        setAuthMsg("Session expired. Please sign in again.");
        supabase.auth.signOut().catch(() => {});
        return { token: "", transientError: false };
      } catch {
        return { token: "", transientError: true };
      } finally {
        refreshPromiseRef.current = null;
      }
    })();

    refreshPromiseRef.current = p;
    return p;
  }, [supabase]);

  const resolveFreshToken = useCallback(
    async (): Promise<string> => {
      if (!supabase) return "";
      try {
        const { data } = await supabase.auth.getSession();
        const session = data.session;
        if (!session) {
          setSessionToken("");
          return "";
        }
        const expiresMs = (session.expires_at ?? 0) * 1000;
        if (expiresMs && expiresMs < Date.now() + 60_000) {
          const { token } = await refreshSessionSingle();
          return token;
        }
        if (session.access_token) {
          setSessionToken(session.access_token);
          return session.access_token;
        }
      } catch {
        // Transient error reading local session
      }
      return "";
    },
    [supabase, refreshSessionSingle]
  );

  const safeApiFetch = useCallback(
    async (url: string, init: RequestInit = {}, tokenOverride?: string): Promise<Response | null> => {
      if (!supabase) return null;
      const activeToken = tokenOverride || (await resolveFreshToken());
      if (!activeToken) return null;

      const doFetch = async (tok: string) => {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(new DOMException("Request timed out", "TimeoutError")), 12000);
        try {
          const headers = new Headers(init.headers);
          headers.set("Authorization", `Bearer ${tok}`);
          return await fetch(url, { ...init, headers, signal: controller.signal, cache: "no-store" });
        } finally {
          clearTimeout(timer);
        }
      };

      try {
        let res = await doFetch(activeToken);
        if (res.status === 401) {
          const { token: newToken } = await refreshSessionSingle();
          if (!newToken) return null;
          res = await doFetch(newToken);
          if (res.status === 401) {
            const errJson = await res.clone().json().catch(() => null);
            const msg = errJson?.error || "Unauthorized";
            setStatusBanner(`API auth failed (401): ${msg}. Auto-sync paused — sign out and back in or check server config.`);
            setAutoSync(false);
          }
        }
        return res;
      } catch {
        return null;
      }
    },
    [supabase, resolveFreshToken, refreshSessionSingle]
  );

  const loadData = useCallback(
    async (token: string, userId: string, includeAdmin = false) => {
      if (!supabase || fetchingRef.current) return;
      if (typeof navigator !== "undefined" && !navigator.onLine) return;
      fetchingRef.current = true;
      try {
        const activeToken = await resolveFreshToken();
        if (!activeToken) {
          return;
        }

        const [{ data: prof }, { data: st }, { data: gp }, { data: pr }, trigRes, notifRes] = await Promise.all([
          supabase.from("profiles").select("*").eq("id", userId).single(),
          supabase.from("stories").select("*").order("scraped_at", { ascending: false }).limit(40),
          supabase.from("generated_posts").select("*").order("created_at", { ascending: false }).limit(40),
          supabase.from("pipeline_runs").select("*").order("started_at", { ascending: false }).limit(12),
          safeApiFetch("/api/trigger", {}, activeToken),
          safeApiFetch("/api/notifications", {}, activeToken),
        ]);

        // If session was invalidated during this fetch, do not re-populate profile
        if (trigRes === null && !(await supabase.auth.getSession()).data.session) {
          return;
        }

        if (prof) setProfile(prof as Profile);
        setStories((st as Story[]) || []);
        setPosts((gp as GeneratedPost[]) || []);
        setRuns((pr as PipelineRun[]) || []);
        if (trigRes && trigRes.ok) {
          const trigJson = await trigRes.json().catch(() => null);
          if (trigJson?.dispatcher) setDispatcherType(trigJson.dispatcher);
          if (trigJson?.github_run !== undefined) setGithubRun(trigJson.github_run);
        }
        if (notifRes && notifRes.ok) {
          const notifJson = await notifRes.json().catch(() => null);
          if (notifJson?.notifications) setNotifications(notifJson.notifications);
        }
        setLastSyncedAt(new Date().toLocaleTimeString());

        if (trigRes && trigRes.status === 401) {
          return;
        }

        const shouldFetchAdmin =
          prof?.role === "admin" && (includeAdmin || Date.now() - lastAdminSyncRef.current > 60_000);
        if (shouldFetchAdmin) {
          lastAdminSyncRef.current = Date.now();
          const [accRes, igRes] = await Promise.all([
            safeApiFetch("/api/admin/access", {}, activeToken),
            safeApiFetch("/api/admin/ig", {}, activeToken),
          ]);
          if (accRes && accRes.ok) {
            const accJson = await accRes.json().catch(() => null);
            if (accJson) {
              setUsers(accJson.users || []);
              setScrapers(accJson.scrapers || []);
              setAccessRows(accJson.access || []);
            }
          }
          if (igRes && igRes.ok) {
            const igJson = await igRes.json().catch(() => null);
            if (igJson) {
              const list: IgAccount[] = igJson.accounts || [];
              setIgAccounts(list);
              setTokenInputs((prev) => {
                const next = { ...prev };
                for (const a of list) {
                  if (!next[a.account_key]) {
                    next[a.account_key] = { uid: a.ig_user_id || "", token: "" };
                  }
                }
                return next;
              });
            }
          }
        }
      } catch {
        // Non-fatal: next auto-sync tick or manual refresh will retry cleanly
      } finally {
        fetchingRef.current = false;
      }
    },
    [supabase, resolveFreshToken, safeApiFetch]
  );

  useEffect(() => {
    if (!supabase) return;
    supabase.auth
      .getSession()
      .then(async ({ data }) => {
        if (data.session) {
          const fresh = await resolveFreshToken();
          if (fresh) {
            setSessionToken(fresh);
            loadData(fresh, data.session.user.id, true);
          }
        }
      })
      .catch(() => {});

    const { data: authSub } = supabase.auth.onAuthStateChange((event, session) => {
      if (event === "SIGNED_OUT" || !session) {
        setSessionToken("");
        setProfile(null);
        return;
      }
      setSessionToken(session.access_token);
      if (event === "SIGNED_IN" && session.user?.id) {
        loadData(session.access_token, session.user.id, true);
      }
    });

    return () => {
      authSub.subscription.unsubscribe();
    };
  }, [supabase, resolveFreshToken, loadData]);

  // Real-time Supabase subscriptions + smart polling fallback so actions auto-update without reloading
  const isGithubRunning = githubRun?.status === "queued" || githubRun?.status === "in_progress";
  const ghCompletedAt =
    githubRun?.status === "completed" && githubRun.updated_at ? new Date(githubRun.updated_at).getTime() : 0;
  const hasRunningPipeline =
    isGithubRunning ||
    runs.some((r) => {
      if (r.status !== "running") return false;
      const startedMs = new Date(r.started_at).getTime();
      if (Date.now() - startedMs > 15 * 60_000) return false;
      if (ghCompletedAt && startedMs <= ghCompletedAt) return false;
      return true;
    });
  useEffect(() => {
    if (!supabase || !sessionToken || !profile?.id || !autoSync) return;

    let debounceTimer: ReturnType<typeof setTimeout> | null = null;
    const scheduleRefresh = () => {
      if (debounceTimer) clearTimeout(debounceTimer);
      debounceTimer = setTimeout(() => {
        loadData(sessionToken, profile.id);
      }, 350);
    };

    const channel = supabase
      .channel("dashboard-live-updates")
      .on("postgres_changes", { event: "*", schema: "public", table: "stories" }, scheduleRefresh)
      .on("postgres_changes", { event: "*", schema: "public", table: "generated_posts" }, scheduleRefresh)
      .on("postgres_changes", { event: "*", schema: "public", table: "pipeline_runs" }, scheduleRefresh)
      .on("postgres_changes", { event: "*", schema: "public", table: "ig_accounts" }, scheduleRefresh)
      .on("postgres_changes", { event: "*", schema: "public", table: "scraper_access" }, scheduleRefresh)
      .on("postgres_changes", { event: "*", schema: "public", table: "notifications" }, scheduleRefresh)
      .subscribe();

    const intervalMs = hasRunningPipeline || Date.now() < recentTriggerUntil ? 4000 : 15000;
    const pollTimer = setInterval(() => {
      if (typeof document === "undefined" || document.visibilityState === "visible") {
        loadData(sessionToken, profile.id);
      }
    }, intervalMs);

    const onVisibilityOrFocus = () => {
      if (document.visibilityState === "visible") {
        loadData(sessionToken, profile.id);
      }
    };
    window.addEventListener("focus", onVisibilityOrFocus);
    document.addEventListener("visibilitychange", onVisibilityOrFocus);

    return () => {
      if (debounceTimer) clearTimeout(debounceTimer);
      clearInterval(pollTimer);
      window.removeEventListener("focus", onVisibilityOrFocus);
      document.removeEventListener("visibilitychange", onVisibilityOrFocus);
      supabase.removeChannel(channel);
    };
  }, [supabase, sessionToken, profile?.id, autoSync, hasRunningPipeline, recentTriggerUntil, loadData]);

  async function handleAuth(e: React.FormEvent) {
    e.preventDefault();
    if (!supabase) return;
    setAuthMsg("");
    const siteUrl =
      process.env.NEXT_PUBLIC_SITE_URL?.replace(/\/$/, "") ||
      (typeof window !== "undefined" ? window.location.origin : undefined);
    const fn =
      authMode === "signin"
        ? supabase.auth.signInWithPassword({ email, password })
        : supabase.auth.signUp({
            email,
            password,
            options: siteUrl ? { emailRedirectTo: siteUrl } : undefined,
          });
    const { data, error } = await fn;
    if (error) {
      setAuthMsg(error.message);
      return;
    }
    if (data.session) {
      setSessionToken(data.session.access_token);
      loadData(data.session.access_token, data.session.user.id);
    } else {
      setAuthMsg("Check your email to confirm your account, then sign in.");
    }
  }

  const triggerPipeline = useCallback(
    async (publish: boolean, isAutoPilot = false) => {
      if (!sessionToken) return;
      const { slot, istHour } = getIstSlotInfo();
      setBusy(true);
      setStatusBanner(
        isAutoPilot
          ? `UI Auto-Pilot (${String(istHour).padStart(2, "0")}:00 IST): Dispatching hourly pipeline...`
          : "Dispatching cloud news extraction, AI art & Reel music pipeline..."
      );
      try {
        const res = await safeApiFetch("/api/trigger", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ lang: langFilter, count: 2, publish, template: triggerTemplate }),
        });
        if (!res) throw new Error("Request timed out or session expired");
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Trigger failed");
        setLastAutoSlot(slot);
        if (typeof window !== "undefined") {
          window.localStorage.setItem(UI_AUTOPILOT_LAST_SLOT_KEY, slot);
        }
        setStatusBanner(
          isAutoPilot
            ? `UI Auto-Pilot (${String(istHour).padStart(2, "0")}:00 IST) triggered via ${data.dispatcher}: ${data.status || "queued"} — auto-updating live`
            : `Pipeline triggered via ${data.dispatcher}: ${data.status || "queued"} — auto-updating live`
        );
        setRecentTriggerUntil(Date.now() + 90000);
        if (profile) {
          loadData(sessionToken, profile.id);
        }
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Failed to trigger worker";
        setStatusBanner(isAutoPilot ? `UI Auto-Pilot error: ${msg}` : msg);
      } finally {
        setBusy(false);
      }
    },
    [sessionToken, safeApiFetch, langFilter, triggerTemplate, profile, loadData]
  );

  // Hydrate UI-only Auto-Pilot settings from localStorage
  useEffect(() => {
    if (typeof window === "undefined") return;
    const savedEnabled = window.localStorage.getItem(UI_AUTOPILOT_ENABLED_KEY);
    if (savedEnabled !== null) {
      setUiAutoPilot(savedEnabled === "true");
    }
    const savedSlot = window.localStorage.getItem(UI_AUTOPILOT_LAST_SLOT_KEY);
    if (savedSlot) {
      setLastAutoSlot(savedSlot);
    }
  }, []);

  const toggleUiAutoPilot = useCallback(() => {
    setUiAutoPilot((prev) => {
      const next = !prev;
      if (typeof window !== "undefined") {
        window.localStorage.setItem(UI_AUTOPILOT_ENABLED_KEY, String(next));
      }
      return next;
    });
  }, []);

  const autoPilotStateRef = useRef({
    busy,
    hasRunningPipeline,
    runs,
    lastAutoSlot,
    triggerPipeline,
  });
  autoPilotStateRef.current = {
    busy,
    hasRunningPipeline,
    runs,
    lastAutoSlot,
    triggerPipeline,
  };

  // UI-only hourly scheduler: runs every hour from 4:00 AM to 00:00 AM IST while dashboard is open
  useEffect(() => {
    if (!sessionToken || !profile?.id) return;

    const checkAndRunHourly = () => {
      const info = getIstSlotInfo();
      setIstClock(info);
      if (!uiAutoPilot || !info.inWindow) return;

      const state = autoPilotStateRef.current;
      if (state.busy || state.hasRunningPipeline) return;
      if (state.lastAutoSlot === info.slot) return;

      const latestRun = state.runs[0];
      if (latestRun?.started_at) {
        const latestRunSlot = getIstSlotInfo(new Date(latestRun.started_at)).slot;
        if (latestRunSlot === info.slot) {
          setLastAutoSlot(info.slot);
          if (typeof window !== "undefined") {
            window.localStorage.setItem(UI_AUTOPILOT_LAST_SLOT_KEY, info.slot);
          }
          return;
        }
      }

      // Cooldown of 5 minutes between failed auto-attempts so we don't spam on transient errors
      if (Date.now() - lastAutoAttemptMsRef.current < 5 * 60_000) return;
      lastAutoAttemptMsRef.current = Date.now();
      state.triggerPipeline(true, true);
    };

    checkAndRunHourly();
    const timer = setInterval(checkAndRunHourly, 20_000);
    const onWake = () => checkAndRunHourly();
    window.addEventListener("focus", onWake);
    document.addEventListener("visibilitychange", onWake);

    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", onWake);
      document.removeEventListener("visibilitychange", onWake);
    };
  }, [sessionToken, profile?.id, uiAutoPilot]);

  async function toggleAccess(userId: string, scraperId: string, granted: boolean) {
    await safeApiFetch("/api/admin/access", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: granted ? "revoke" : "grant",
        user_id: userId,
        scraper_id: scraperId,
        can_run: true,
        can_publish: true,
      }),
    });
    if (profile) loadData(sessionToken, profile.id, true);
  }

  async function markNotificationRead(id: string) {
    await safeApiFetch("/api/notifications", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id }),
    });
    setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
  }

  async function markAllNotificationsRead() {
    await safeApiFetch("/api/notifications", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mark_all: true }),
    });
    setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
  }

  async function saveIgAccount(acc: IgAccount) {
    const vals = tokenInputs[acc.account_key] || { uid: acc.ig_user_id, token: "" };
    const res = await safeApiFetch("/api/admin/ig", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        account_key: acc.account_key,
        ig_user_id: vals.uid,
        access_token: vals.token,
        auto_publish: acc.auto_publish,
      }),
    });
    if (res && res.ok && profile) {
      setStatusBanner(`Saved IG Graph API connection for ${acc.display_name}`);
      loadData(sessionToken, profile.id, true);
    }
  }

  if (!supabase) {
    return (
      <main style={{ maxWidth: 720, margin: "72px auto", padding: 28, background: "#11151e", border: "1px solid #232b3b", borderRadius: 16 }}>
        <h1 style={{ fontSize: 22, marginBottom: 10 }}>IGnews Automator — Cloud Setup Required</h1>
        <p style={{ color: "#94a3b8", lineHeight: 1.6 }}>
          Add <code>NEXT_PUBLIC_SUPABASE_URL</code>, <code>NEXT_PUBLIC_SUPABASE_ANON_KEY</code>, and{" "}
          <code>SUPABASE_SERVICE_ROLE_KEY</code> to <code>web/.env.local</code> (or Vercel Environment Variables), and run{" "}
          <code>supabase/migrations/001_schema.sql</code> in Supabase SQL Editor.
        </p>
      </main>
    );
  }

  if (!sessionToken || !profile) {
    return (
      <main style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 24 }}>
        <form
          onSubmit={handleAuth}
          style={{
            width: "100%",
            maxWidth: 400,
            background: "#11151e",
            border: "1px solid #232b3b",
            borderRadius: 16,
            padding: 28,
            display: "flex",
            flexDirection: "column",
            gap: 14,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <span style={{ width: 32, height: 32, borderRadius: 8, background: "#e11d48", display: "grid", placeItems: "center", fontWeight: 800 }}>
              UD
            </span>
            <div>
              <div style={{ fontWeight: 800, fontSize: 16 }}>IGnews Automator</div>
              <div style={{ color: "#94a3b8", fontSize: 12 }}>Hindi + English Cloud News Studio</div>
            </div>
          </div>

          <input
            type="email"
            required
            placeholder="Email address"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            style={{ padding: "10px 12px", borderRadius: 8, border: "1px solid #232b3b", background: "#080a0f", color: "#fff" }}
          />
          <input
            type="password"
            required
            placeholder="Password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            style={{ padding: "10px 12px", borderRadius: 8, border: "1px solid #232b3b", background: "#080a0f", color: "#fff" }}
          />
          {authMsg && <div style={{ color: "#f59e0b", fontSize: 13 }}>{authMsg}</div>}
          <button
            type="submit"
            style={{ padding: "11px 16px", borderRadius: 8, border: "none", background: "#e11d48", color: "#fff", fontWeight: 700, cursor: "pointer" }}
          >
            {authMode === "signin" ? "Sign In" : "Create Account (First user = Admin)"}
          </button>
          <button
            type="button"
            onClick={() => setAuthMode(authMode === "signin" ? "signup" : "signin")}
            style={{ background: "transparent", border: "none", color: "#94a3b8", fontSize: 13, cursor: "pointer" }}
          >
            {authMode === "signin" ? "Need an account? Sign up" : "Already have an account? Sign in"}
          </button>
          <Link
            href="/studio"
            style={{
              marginTop: 6,
              padding: "10px 14px",
              borderRadius: 8,
              border: "1px solid #323d52",
              background: "#171d29",
              color: "#facc15",
              fontWeight: 700,
              fontSize: 13,
              textAlign: "center",
              textDecoration: "none",
            }}
          >
            Open Local 9:16 Studio (No Sign-In Needed) →
          </Link>
        </form>
      </main>
    );
  }

  const visiblePosts = posts.filter((p) => langFilter === "all" || p.language === langFilter);
  const visibleStories = stories.filter((s) => langFilter === "all" || s.language === langFilter);

  return (
    <div style={{ minHeight: "100vh", padding: "20px 28px", maxWidth: 1360, margin: "0 auto" }}>
      <header style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 14, paddingBottom: 18, borderBottom: "1px solid #232b3b" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <span style={{ width: 38, height: 38, borderRadius: 10, background: "linear-gradient(135deg,#e11d48,#881337)", display: "grid", placeItems: "center", fontWeight: 900 }}>
            UD
          </span>
          <div>
            <h1 style={{ margin: 0, fontSize: 19, fontWeight: 800 }}>IGnews Cloud Automator</h1>
            <div style={{ color: "#94a3b8", fontSize: 12 }}>
              Signed in as {profile.email} ({profile.role})
            </div>
          </div>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10 }}>
          {(["all", "en", "hi"] as const).map((l) => (
            <button
              key={l}
              onClick={() => setLangFilter(l)}
              style={{
                padding: "8px 14px",
                borderRadius: 8,
                border: "1px solid #232b3b",
                background: langFilter === l ? "#e11d48" : "#11151e",
                color: "#fff",
                fontWeight: 700,
                fontSize: 13,
                cursor: "pointer",
              }}
            >
              {l === "all" ? "All (EN + HI)" : l === "en" ? "English" : "हिंदी (Hindi)"}
            </button>
          ))}

          <select
            value={triggerTemplate}
            onChange={(e) => setTriggerTemplate(e.target.value)}
            style={{
              padding: "8px 10px",
              borderRadius: 8,
              border: "1px solid #232b3b",
              background: "#11151e",
              color: "#fff",
              fontWeight: 700,
              fontSize: 12.5,
            }}
          >
            <option value="auto">Auto (Morning/Regular/Tweet)</option>
            <option value="morning_zennews">Morning Broadsheet</option>
            <option value="regular_news">Regular News</option>
            <option value="tweet_news">Tweet Card</option>
            <option value="style1_carousel">Style 1 Carousel (6-Page)</option>
            <option value="style2_carousel">Style 2 Carousel (6-Page)</option>
          </select>

          <button
            disabled={busy}
            onClick={() => triggerPipeline(true)}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 8,
              padding: "9px 16px",
              borderRadius: 8,
              border: "none",
              background: "#10b981",
              color: "#051b11",
              fontWeight: 800,
              fontSize: 13,
              cursor: "pointer",
            }}
          >
            <Play size={15} /> {busy ? "Running..." : "Run Cloud Cycle + Publish"}
          </button>

          <Link
            href="/studio"
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "9px 14px",
              borderRadius: 8,
              border: "1px solid #323d52",
              background: "#171d29",
              color: "#facc15",
              fontWeight: 700,
              fontSize: 13,
              textDecoration: "none",
            }}
          >
            <Sparkles size={15} /> Local 9:16 Studio
          </Link>

          <button
            onClick={() => {
              setShowStatus((s) => !s);
              loadData(sessionToken, profile.id);
            }}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "8px 12px",
              borderRadius: 8,
              border: "1px solid #232b3b",
              background: showStatus ? "#1e293b" : "#11151e",
              color: "#e2e8f0",
              fontWeight: 700,
              fontSize: 12.5,
              cursor: "pointer",
            }}
          >
            <Activity size={14} color={busy || hasRunningPipeline ? "#facc15" : "#10b981"} />
            Current Status
          </button>

          <button
            onClick={toggleUiAutoPilot}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "8px 12px",
              borderRadius: 8,
              border: `1px solid ${uiAutoPilot ? "#1d4ed8" : "#232b3b"}`,
              background: uiAutoPilot ? "#0f1e3a" : "#11151e",
              color: uiAutoPilot ? "#60a5fa" : "#94a3b8",
              fontWeight: 700,
              fontSize: 12,
              cursor: "pointer",
            }}
            title={
              uiAutoPilot
                ? `UI Auto-Pilot active (4:00 AM–00:00 AM IST). Next run: ${istClock.nextRunLabel}${lastAutoSlot ? ` • Last slot: ${lastAutoSlot}` : ""}`
                : "Enable UI-only hourly auto-run (4:00 AM–00:00 AM IST)"
            }
          >
            <Clock size={14} color={uiAutoPilot ? (istClock.inWindow ? "#60a5fa" : "#facc15") : "#64748b"} />
            {uiAutoPilot
              ? istClock.inWindow
                ? `Auto-Run 4AM–12AM: ON (${istClock.nextRunLabel})`
                : "Auto-Run 4AM–12AM: Quiet (1–3AM)"
              : "Auto-Run 4AM–12AM: OFF"}
          </button>

          <button
            onClick={() => setAutoSync((v) => !v)}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "8px 12px",
              borderRadius: 8,
              border: "1px solid #232b3b",
              background: autoSync ? "#0f291e" : "#11151e",
              color: autoSync ? "#10b981" : "#94a3b8",
              fontWeight: 700,
              fontSize: 12,
              cursor: "pointer",
            }}
            title={lastSyncedAt ? `Last synced at ${lastSyncedAt}` : "Toggle automatic live updates"}
          >
            <span
              style={{
                width: 7,
                height: 7,
                borderRadius: "50%",
                background: autoSync ? "#10b981" : "#64748b",
              }}
            />
            {autoSync ? (hasRunningPipeline ? "Live (Syncing 4s)" : "Auto-Sync ON") : "Auto-Sync OFF"}
          </button>

          <button
            onClick={() => loadData(sessionToken, profile.id, true)}
            style={{ padding: 9, borderRadius: 8, border: "1px solid #232b3b", background: "#11151e", color: "#cbd5e1", cursor: "pointer" }}
            title={lastSyncedAt ? `Refresh now (Last: ${lastSyncedAt})` : "Refresh"}
          >
            <RefreshCw size={16} />
          </button>

          <button
            onClick={() => {
              supabase.auth.signOut();
              setSessionToken("");
              setProfile(null);
            }}
            style={{ padding: 9, borderRadius: 8, border: "1px solid #232b3b", background: "#11151e", color: "#cbd5e1", cursor: "pointer" }}
            title="Sign Out"
          >
            <LogOut size={16} />
          </button>
        </div>
      </header>

      {showStatus && (
        <section
          style={{
            marginTop: 14,
            padding: 16,
            borderRadius: 12,
            background: "#11151e",
            border: "1px solid #2e374b",
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))",
            gap: 12,
          }}
        >
          <div>
            <div style={{ fontSize: 11, fontWeight: 700, color: "#94a3b8" }}>CURRENT ACTION</div>
            <div style={{ fontSize: 14, fontWeight: 800, marginTop: 4, color: busy || hasRunningPipeline ? "#facc15" : githubRun?.conclusion === "failure" ? "#ef4444" : "#10b981" }}>
              {busy
                ? "Dispatching Pipeline..."
                : isGithubRunning
                  ? `GitHub Actions: ${githubRun?.status.replace("_", " ")}...`
                  : hasRunningPipeline
                    ? "Pipeline Running..."
                    : githubRun?.conclusion === "failure"
                      ? "Last GitHub Run Failed"
                      : "Idle / Ready"}
            </div>
            {githubRun?.html_url && (
              <a
                href={githubRun.html_url}
                target="_blank"
                rel="noreferrer"
                style={{ fontSize: 11.5, color: "#38bdf8", textDecoration: "underline", display: "inline-block", marginTop: 3 }}
              >
                View GitHub Run ({githubRun.conclusion || githubRun.status}) →
              </a>
            )}
          </div>
          <div>
            <div style={{ fontSize: 11, fontWeight: 700, color: "#94a3b8" }}>LATEST PIPELINE RUN</div>
            <div style={{ fontSize: 13, fontWeight: 700, marginTop: 4, color: "#e2e8f0" }}>
              {runs[0] ? `${runs[0].status.toUpperCase()} (${runs[0].processed_count} ok, ${runs[0].error_count} err)` : dispatcherType === "github_actions" && githubRun ? `GH: ${githubRun.conclusion || githubRun.status}` : "No runs yet"}
            </div>
            {runs[0] && (
              <div style={{ fontSize: 11, color: "#94a3b8", marginTop: 2 }}>
                {new Date(runs[0].started_at).toLocaleString()}
              </div>
            )}
          </div>
          <div>
            <div style={{ fontSize: 11, fontWeight: 700, color: "#94a3b8" }}>CONTENT COUNTS</div>
            <div style={{ fontSize: 14, fontWeight: 800, marginTop: 4, color: "#e2e8f0" }}>
              {posts.length} Posts • {stories.length} Stories
            </div>
          </div>
          <div>
            <div style={{ fontSize: 11, fontWeight: 700, color: "#94a3b8" }}>AUTO-SYNC</div>
            <div style={{ fontSize: 13, fontWeight: 700, marginTop: 4, color: autoSync ? "#10b981" : "#94a3b8" }}>
              {autoSync ? "ON (Live)" : "OFF"} {lastSyncedAt ? `• ${lastSyncedAt}` : ""}
            </div>
          </div>
          <div>
            <div style={{ fontSize: 11, fontWeight: 700, color: "#94a3b8" }}>UI AUTO-PILOT (4AM–12AM IST)</div>
            <div style={{ fontSize: 13, fontWeight: 700, marginTop: 4, color: uiAutoPilot ? (istClock.inWindow ? "#60a5fa" : "#facc15") : "#94a3b8" }}>
              {uiAutoPilot
                ? istClock.inWindow
                  ? `Active • Next: ${istClock.nextRunLabel}`
                  : "Quiet Hours (1AM–3AM IST)"
                : "Disabled"}
            </div>
            {lastAutoSlot && (
              <div style={{ fontSize: 11, color: "#94a3b8", marginTop: 2 }}>
                Last slot: {lastAutoSlot} IST
              </div>
            )}
          </div>
        </section>
      )}

      {statusBanner && (
        <div style={{ marginTop: 14, padding: "10px 14px", borderRadius: 10, background: "#171d29", border: "1px solid #323d52", fontSize: 13, color: "#facc15" }}>
          {statusBanner}
        </div>
      )}

      {notifications.some((n) => !n.is_read) && (
        <section style={{ marginTop: 14, padding: "12px 16px", borderRadius: 12, background: "#2a1215", border: "1px solid #9f1239", display: "flex", flexDirection: "column", gap: 8 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 800, fontSize: 13, color: "#fda4af" }}>
              <AlertTriangle size={16} /> Persistent Automation Alerts ({notifications.filter((n) => !n.is_read).length})
            </div>
            <button
              onClick={markAllNotificationsRead}
              style={{ fontSize: 11, fontWeight: 700, padding: "4px 10px", borderRadius: 6, border: "1px solid #fb7185", background: "transparent", color: "#fecdd3", cursor: "pointer" }}
            >
              Mark All Read
            </button>
          </div>
          {notifications.filter((n) => !n.is_read).slice(0, 4).map((n) => (
            <div key={n.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, padding: "8px 10px", borderRadius: 8, background: "rgba(0,0,0,0.28)" }}>
              <div>
                <div style={{ fontSize: 12, fontWeight: 700, color: "#fff" }}>{n.title}</div>
                <div style={{ fontSize: 11, color: "#fecdd3", marginTop: 2 }}>{n.message}</div>
                <div style={{ fontSize: 10, color: "#fda4af", marginTop: 3 }}>{new Date(n.created_at).toLocaleString()}</div>
              </div>
              <button
                onClick={() => markNotificationRead(n.id)}
                style={{ fontSize: 11, padding: "3px 8px", borderRadius: 6, border: "1px solid #4c1d24", background: "#1f1215", color: "#fda4af", cursor: "pointer", whiteSpace: "nowrap" }}
              >
                Dismiss
              </button>
            </div>
          ))}
        </section>
      )}

      <nav style={{ display: "flex", gap: 10, marginTop: 18, marginBottom: 20 }}>
        <button
          onClick={() => setTab("posts")}
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 8,
            padding: "9px 16px",
            borderRadius: 9,
            border: "1px solid #232b3b",
            background: tab === "posts" ? "#171d29" : "transparent",
            color: tab === "posts" ? "#fff" : "#94a3b8",
            fontWeight: 700,
            cursor: "pointer",
          }}
        >
          <Sparkles size={16} /> Generated Posts & Reels ({visiblePosts.length})
        </button>
        <button
          onClick={() => setTab("stories")}
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 8,
            padding: "9px 16px",
            borderRadius: 9,
            border: "1px solid #232b3b",
            background: tab === "stories" ? "#171d29" : "transparent",
            color: tab === "stories" ? "#fff" : "#94a3b8",
            fontWeight: 700,
            cursor: "pointer",
          }}
        >
          <Flame size={16} /> Extracted Stories & Images ({visibleStories.length})
        </button>
        {profile.role === "admin" && (
          <button
            onClick={() => {
              setTab("admin");
              loadData(sessionToken, profile.id, true);
            }}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 8,
              padding: "9px 16px",
              borderRadius: 9,
              border: "1px solid #232b3b",
              background: tab === "admin" ? "#171d29" : "transparent",
              color: tab === "admin" ? "#fff" : "#94a3b8",
              fontWeight: 700,
              cursor: "pointer",
            }}
          >
            <Shield size={16} /> Admin Panel & IG Connections
          </button>
        )}
      </nav>

      {tab === "posts" && (
        <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(330px, 1fr))", gap: 18 }}>
          {visiblePosts.map((p) => (
            <article key={p.id} style={{ background: "#11151e", border: "1px solid #232b3b", borderRadius: 14, overflow: "hidden", display: "flex", flexDirection: "column" }}>
              <div style={{ padding: "12px 14px", borderBottom: "1px solid #232b3b", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span style={{ fontSize: 11, fontWeight: 800, padding: "4px 9px", borderRadius: 6, background: "#e11d48", color: "#fff" }}>
                  {p.language.toUpperCase()} • {p.template_name}
                </span>
                <span style={{ fontSize: 12, color: p.status === "published" ? "#10b981" : "#f59e0b", fontWeight: 700, display: "inline-flex", alignItems: "center", gap: 5 }}>
                  <CheckCircle2 size={14} /> {p.status}
                </span>
              </div>

              {p.post_image_url?.startsWith("http") ? (
                <img src={p.post_image_url} alt={p.headline_top} style={{ width: "100%", height: 240, objectFit: "cover" }} />
              ) : p.source_image_url ? (
                <img src={p.source_image_url} alt={p.headline_top} style={{ width: "100%", height: 180, objectFit: "cover", opacity: 0.78 }} />
              ) : null}

              <div style={{ padding: 16, display: "flex", flexDirection: "column", gap: 8 }}>
                <div style={{ fontSize: 11, fontWeight: 700, color: "#f59e0b" }}>{p.kicker}</div>
                <div style={{ fontSize: 18, fontWeight: 800, lineHeight: 1.25 }}>
                  {p.headline_top} <span style={{ color: "#facc15" }}>{p.headline_highlight}</span>
                </div>
                <p style={{ margin: 0, fontSize: 13, color: "#94a3b8" }}>{p.subheadline}</p>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 6, fontSize: 11, color: "#cbd5e1" }}>
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 4, padding: "4px 8px", borderRadius: 6, background: "#171d29" }}>
                    <Music size={12} /> {p.music_track || "Auto Mood Bed"}
                  </span>
                  <span style={{ padding: "4px 8px", borderRadius: 6, background: "#171d29" }}>
                    Char: {p.character_provider || "studio-svg"}
                  </span>
                </div>
              </div>
            </article>
          ))}
          {visiblePosts.length === 0 && (
            <div style={{ color: "#94a3b8", padding: 24 }}>No generated posts yet. Click &ldquo;Run Cloud Cycle + Publish&rdquo; above.</div>
          )}
        </section>
      )}

      {tab === "stories" && (
        <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(330px, 1fr))", gap: 16 }}>
          {visibleStories.map((s) => (
            <article key={s.id} style={{ background: "#11151e", border: "1px solid #232b3b", borderRadius: 14, overflow: "hidden" }}>
              {s.image_url ? (
                <img src={s.image_url} alt={s.title} style={{ width: "100%", height: 180, objectFit: "cover" }} />
              ) : (
                <div style={{ height: 110, display: "grid", placeItems: "center", background: "#080a0f", color: "#64748b" }}>
                  <ImageIcon size={24} />
                </div>
              )}
              <div style={{ padding: 14 }}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: "#f59e0b", fontWeight: 700, marginBottom: 6 }}>
                  <span>{s.language.toUpperCase()} • {s.primary_source}</span>
                  <span>Score {s.psychology_score}/100</span>
                </div>
                <a href={s.url} target="_blank" rel="noreferrer" style={{ fontWeight: 700, fontSize: 15, lineHeight: 1.35, display: "block", marginBottom: 8 }}>
                  {s.title}
                </a>
                <p style={{ margin: 0, fontSize: 12.5, color: "#94a3b8" }}>{s.summary}</p>
              </div>
            </article>
          ))}
        </section>
      )}

      {tab === "admin" && profile.role === "admin" && (
        <div style={{ display: "grid", gap: 22 }}>
          <section style={{ background: "#11151e", border: "1px solid #232b3b", borderRadius: 14, padding: 20 }}>
            <h2 style={{ margin: "0 0 12px", fontSize: 16, display: "flex", alignItems: "center", gap: 8 }}>
              <Users size={18} /> Per-User Scraper Access Control
            </h2>
            <div style={{ display: "grid", gap: 10 }}>
              {users.map((u) => (
                <div key={u.id} style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 12, padding: 12, background: "#080a0f", borderRadius: 10, border: "1px solid #232b3b" }}>
                  <div>
                    <div style={{ fontWeight: 700 }}>{u.email}</div>
                    <div style={{ fontSize: 12, color: "#94a3b8" }}>ID: {u.id} • Role: {u.role}</div>
                  </div>
                  <div style={{ display: "flex", gap: 8 }}>
                    {scrapers.map((sc) => {
                      const granted = accessRows.some((a) => a.user_id === u.id && a.scraper_id === sc.id);
                      return (
                        <button
                          key={sc.id}
                          onClick={() => toggleAccess(u.id, sc.id, granted)}
                          style={{
                            padding: "7px 12px",
                            borderRadius: 8,
                            border: "1px solid #323d52",
                            background: granted ? "#10b981" : "#171d29",
                            color: granted ? "#051b11" : "#cbd5e1",
                            fontWeight: 700,
                            fontSize: 12,
                            cursor: "pointer",
                          }}
                        >
                          {sc.id}: {granted ? "Granted" : "Revoked"}
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section style={{ background: "#11151e", border: "1px solid #232b3b", borderRadius: 14, padding: 20 }}>
            <h2 style={{ margin: "0 0 12px", fontSize: 16 }}>Instagram Graph API Cloud Accounts (Auto Token Refresh + Auto Music)</h2>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", gap: 16 }}>
              {igAccounts.map((acc) => (
                <div key={acc.account_key} style={{ background: "#080a0f", border: "1px solid #232b3b", borderRadius: 12, padding: 16, display: "grid", gap: 10 }}>
                  <div style={{ fontWeight: 800 }}>{acc.display_name} ({acc.language.toUpperCase()})</div>
                  <input
                    placeholder="IG Business User ID"
                    value={tokenInputs[acc.account_key]?.uid || ""}
                    onChange={(e) =>
                      setTokenInputs((prev) => ({
                        ...prev,
                        [acc.account_key]: { ...prev[acc.account_key], uid: e.target.value },
                      }))
                    }
                    style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid #232b3b", background: "#11151e", color: "#fff" }}
                  />
                  <input
                    type="password"
                    placeholder="Paste Long-Lived Meta Access Token (leave blank to keep existing)"
                    value={tokenInputs[acc.account_key]?.token || ""}
                    onChange={(e) =>
                      setTokenInputs((prev) => ({
                        ...prev,
                        [acc.account_key]: { ...prev[acc.account_key], token: e.target.value },
                      }))
                    }
                    style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid #232b3b", background: "#11151e", color: "#fff" }}
                  />
                  <div style={{ fontSize: 12, color: "#94a3b8" }}>
                    Token expires: {acc.token_expires_at ? new Date(acc.token_expires_at).toLocaleDateString() : "Not set"} • Music: {acc.music_mode}
                  </div>
                  <button
                    onClick={() => saveIgAccount(acc)}
                    style={{ padding: "9px 14px", borderRadius: 8, border: "none", background: "#e11d48", color: "#fff", fontWeight: 700, cursor: "pointer" }}
                  >
                    Save Connection
                  </button>
                </div>
              ))}
            </div>
          </section>

          <section style={{ background: "#11151e", border: "1px solid #232b3b", borderRadius: 14, padding: 20 }}>
            <h2 style={{ margin: "0 0 10px", fontSize: 16 }}>Recent Cloud Pipeline Runs</h2>
            <div style={{ display: "grid", gap: 8, fontSize: 13 }}>
              {runs.map((r) => (
                <div key={r.id} style={{ display: "flex", justifyContent: "space-between", padding: "8px 12px", background: "#080a0f", borderRadius: 8 }}>
                  <span>{new Date(r.started_at).toLocaleString()}</span>
                  <span>Processed: {r.processed_count} • Errors: {r.error_count}</span>
                  <span style={{ color: r.status === "success" ? "#10b981" : "#f59e0b", fontWeight: 700 }}>{r.status}</span>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
