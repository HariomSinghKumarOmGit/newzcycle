"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Activity, ArrowLeft, Film, Image as ImageIcon, Layers, Play, RefreshCw, Sparkles } from "lucide-react";

type WorkerHealth = {
  ok: boolean;
  brand_name?: string;
  supabase_configured?: boolean;
  gemini_configured?: boolean;
  groq_configured?: boolean;
  busy?: boolean;
};

type MediaItem = {
  name: string;
  rel_path: string;
  folder: string;
  kind: "image" | "video";
  mtime: number;
};

const TEMPLATE_OPTIONS = [
  { id: "style1_carousel", label: "Style 1 Carousel (6-Page Clean Magazine)" },
  { id: "style2_carousel", label: "Style 2 Carousel (6-Page Yellow B&W Editorial)" },
  { id: "magazine_carousel", label: "Magazine Hybrid Carousel (5 Spread Pages)" },
  { id: "morning_zennews", label: "Morning Broadsheet (ZENNEWS)" },
  { id: "regular_news", label: "Regular News (2-Img + Big Text)" },
  { id: "tweet_news", label: "Tweet / Quote Card (Soft Portrait Fade)" },
  { id: "twitter_reel", label: "Twitter / X Viral Video Reel (9:16)" },
  { id: "breaking_spotlight", label: "Breaking Spotlight (Dark Condensed)" },
  { id: "classic_carousel", label: "Classic Carousel (Cover + Bullets + CTA)" },
  { id: "auto", label: "Auto Cycle Single Templates" },
  { id: "style1_p1", label: "Style 1 Single: Page 01" },
  { id: "style1_p5", label: "Style 1 Single: Page 05 (1-2-3 Breakdown)" },
  { id: "style2_p1", label: "Style 2 Single: Page 01 (Underlined + B&W)" },
  { id: "style2_p4", label: "Style 2 Single: Page 04 (Yellow Frame + Quote)" },
];

export default function LocalStudioPage() {
  const [items, setItems] = useState<MediaItem[]>([]);
  const [brandName, setBrandName] = useState("ZENNEWS");
  const [lang, setLang] = useState<"all" | "en" | "hi">("all");
  const [template, setTemplate] = useState("style1_carousel");
  const [count, setCount] = useState(1);
  const [useCached, setUseCached] = useState(true);
  const [folderFilter, setFolderFilter] = useState("all");
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");
  const [autoSync, setAutoSync] = useState(true);
  const [lastUpdated, setLastUpdated] = useState("");
  const [showStatus, setShowStatus] = useState(false);
  const [workerHealth, setWorkerHealth] = useState<WorkerHealth | null>(null);
  const [workerOnline, setWorkerOnline] = useState<boolean | null>(null);
  const loadingRef = useRef(false);

  const loadOutputs = useCallback(async () => {
    if (loadingRef.current) return;
    loadingRef.current = true;
    try {
      const res = await fetch("/api/local", { cache: "no-store" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to load local outputs");
      const nextItems: MediaItem[] = data.items || [];
      setItems((prev) => {
        if (
          prev.length === nextItems.length &&
          prev.every((p, idx) => p.rel_path === nextItems[idx].rel_path && p.mtime === nextItems[idx].mtime)
        ) {
          return prev;
        }
        return nextItems;
      });
      if (data.brand_name) setBrandName(data.brand_name);
      if (data.health) setWorkerHealth(data.health as WorkerHealth);
      setWorkerOnline(true);
      setLastUpdated(new Date().toLocaleTimeString());
    } catch (err) {
      setWorkerOnline(false);
      setStatusMsg(err instanceof Error ? err.message : "Could not reach local worker");
    } finally {
      loadingRef.current = false;
    }
  }, []);

  useEffect(() => {
    loadOutputs();
  }, [loadOutputs]);

  // Auto-poll local worker outputs so new/updated renders appear live without page reload
  useEffect(() => {
    if (!autoSync) return;
    const intervalMs = busy ? 2500 : 6000;
    const timer = setInterval(() => {
      if (typeof document === "undefined" || document.visibilityState === "visible") {
        loadOutputs();
      }
    }, intervalMs);

    const onVisibilityOrFocus = () => {
      if (document.visibilityState === "visible") {
        loadOutputs();
      }
    };
    window.addEventListener("focus", onVisibilityOrFocus);
    document.addEventListener("visibilitychange", onVisibilityOrFocus);

    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", onVisibilityOrFocus);
      document.removeEventListener("visibilitychange", onVisibilityOrFocus);
    };
  }, [autoSync, busy, loadOutputs]);

  async function handleGenerate() {
    setBusy(true);
    setStatusMsg("Rendering 9:16 assets & Reel MP4 via local Playwright + ffmpeg worker...");
    try {
      const languages = lang === "all" ? ["en", "hi"] : [lang];
      const isCarousel =
        template === "style1_carousel" ||
        template === "style2_carousel" ||
        template === "magazine_carousel" ||
        template === "classic_carousel";
      const carouselStyle =
        template === "style2_carousel"
          ? "style2"
          : template === "magazine_carousel"
            ? "magazine"
            : template === "classic_carousel"
              ? "classic"
              : "style1";
      const res = await fetch("/api/local", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          languages,
          count,
          template,
          carousel: isCarousel,
          carousel_style: carouselStyle,
          use_cached: useCached,
          force: true,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || data.error || "Generation failed");
      setStatusMsg(
        `Generated ${data.processed_count || 0} bundle(s) cleanly! (${data.error_count || 0} errors)`
      );
      await loadOutputs();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Generation failed");
    } finally {
      setBusy(false);
    }
  }

  const folders = Array.from(new Set(items.map((i) => i.folder)));
  const visibleItems = items.filter((i) => folderFilter === "all" || i.folder === folderFilter);

  return (
    <div style={{ minHeight: "100vh", padding: "24px 28px", maxWidth: 1400, margin: "0 auto" }}>
      <header
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 14,
          paddingBottom: 18,
          borderBottom: "1px solid #232b3b",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <Link
            href="/"
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "8px 12px",
              borderRadius: 8,
              border: "1px solid #232b3b",
              background: "#11151e",
              color: "#cbd5e1",
              fontSize: 13,
              fontWeight: 600,
              textDecoration: "none",
            }}
          >
            <ArrowLeft size={15} /> Cloud Dashboard
          </Link>
          <div>
            <h1 style={{ margin: 0, fontSize: 20, fontWeight: 800 }}>
              {brandName} — Local 9:16 Studio
            </h1>
            <div style={{ fontSize: 12, color: "#94a3b8" }}>
              Generate & preview Morning Broadsheets, Regular Posts, Tweets, 5-Page Magazine Carousels & Reels locally
            </div>
          </div>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <button
            onClick={() => {
              setShowStatus((s) => !s);
              loadOutputs();
            }}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "9px 12px",
              borderRadius: 8,
              border: "1px solid #232b3b",
              background: showStatus ? "#1e293b" : "#11151e",
              color: "#e2e8f0",
              fontWeight: 700,
              fontSize: 12.5,
              cursor: "pointer",
            }}
          >
            <Activity size={14} color={workerOnline === false ? "#ef4444" : busy || workerHealth?.busy ? "#facc15" : "#10b981"} />
            Current Status
          </button>

          <button
            onClick={() => setAutoSync((v) => !v)}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "9px 12px",
              borderRadius: 8,
              border: "1px solid #232b3b",
              background: autoSync ? "#0f291e" : "#11151e",
              color: autoSync ? "#10b981" : "#94a3b8",
              fontWeight: 700,
              fontSize: 12.5,
              cursor: "pointer",
            }}
            title={lastUpdated ? `Last updated at ${lastUpdated}` : "Toggle automatic live gallery updates"}
          >
            <span
              style={{
                width: 7,
                height: 7,
                borderRadius: "50%",
                background: autoSync ? "#10b981" : "#64748b",
              }}
            />
            {autoSync ? (busy ? "Live (Syncing 2.5s)" : "Auto-Sync ON") : "Auto-Sync OFF"}
          </button>

          <button
            onClick={loadOutputs}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "9px 14px",
              borderRadius: 8,
              border: "1px solid #232b3b",
              background: "#11151e",
              color: "#e2e8f0",
              fontWeight: 700,
              fontSize: 13,
              cursor: "pointer",
            }}
            title={lastUpdated ? `Last updated at ${lastUpdated}` : "Refresh Gallery"}
          >
            <RefreshCw size={15} /> Refresh Gallery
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
            gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
            gap: 12,
          }}
        >
          <div>
            <div style={{ fontSize: 11, fontWeight: 700, color: "#94a3b8" }}>LOCAL WORKER</div>
            <div style={{ fontSize: 14, fontWeight: 800, marginTop: 4, color: workerOnline === false ? "#ef4444" : "#10b981" }}>
              {workerOnline === null ? "Checking..." : workerOnline ? "Online (Port 8000)" : "Unreachable"}
            </div>
          </div>
          <div>
            <div style={{ fontSize: 11, fontWeight: 700, color: "#94a3b8" }}>CURRENT ACTION</div>
            <div style={{ fontSize: 14, fontWeight: 800, marginTop: 4, color: busy || workerHealth?.busy ? "#facc15" : "#e2e8f0" }}>
              {busy || workerHealth?.busy ? "Generating Assets..." : "Idle / Ready"}
            </div>
          </div>
          <div>
            <div style={{ fontSize: 11, fontWeight: 700, color: "#94a3b8" }}>OUTPUT GALLERY</div>
            <div style={{ fontSize: 14, fontWeight: 800, marginTop: 4, color: "#e2e8f0" }}>
              {items.length} file(s) • {folders.length} folder(s)
            </div>
          </div>
          <div>
            <div style={{ fontSize: 11, fontWeight: 700, color: "#94a3b8" }}>AI & CLOUD CONFIG</div>
            <div style={{ fontSize: 12.5, fontWeight: 700, marginTop: 4, color: "#cbd5e1" }}>
              Gemini: {workerHealth?.gemini_configured ? "OK" : "No"} • Groq: {workerHealth?.groq_configured ? "OK" : "No"}
            </div>
          </div>
          <div>
            <div style={{ fontSize: 11, fontWeight: 700, color: "#94a3b8" }}>AUTO-SYNC</div>
            <div style={{ fontSize: 12.5, fontWeight: 700, marginTop: 4, color: "#cbd5e1" }}>
              {autoSync ? "ON" : "OFF"} {lastUpdated ? `• ${lastUpdated}` : ""}
            </div>
          </div>
        </section>
      )}

      <section
        style={{
          marginTop: 18,
          padding: 18,
          borderRadius: 14,
          background: "#11151e",
          border: "1px solid #232b3b",
          display: "flex",
          flexWrap: "wrap",
          gap: 14,
          alignItems: "flex-end",
        }}
      >
        <div>
          <label style={{ display: "block", fontSize: 11, fontWeight: 700, color: "#94a3b8", marginBottom: 6 }}>
            TEMPLATE / CAROUSEL
          </label>
          <select
            value={template}
            onChange={(e) => setTemplate(e.target.value)}
            style={{
              padding: "9px 12px",
              borderRadius: 8,
              border: "1px solid #2e374b",
              background: "#080a0f",
              color: "#fff",
              fontSize: 13,
              fontWeight: 600,
            }}
          >
            {TEMPLATE_OPTIONS.map((opt) => (
              <option key={opt.id} value={opt.id}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label style={{ display: "block", fontSize: 11, fontWeight: 700, color: "#94a3b8", marginBottom: 6 }}>
            LANGUAGE
          </label>
          <select
            value={lang}
            onChange={(e) => setLang(e.target.value as "all" | "en" | "hi")}
            style={{
              padding: "9px 12px",
              borderRadius: 8,
              border: "1px solid #2e374b",
              background: "#080a0f",
              color: "#fff",
              fontSize: 13,
              fontWeight: 600,
            }}
          >
            <option value="all">Both (English + Hindi)</option>
            <option value="en">English Only</option>
            <option value="hi">Hindi Only</option>
          </select>
        </div>

        <div>
          <label style={{ display: "block", fontSize: 11, fontWeight: 700, color: "#94a3b8", marginBottom: 6 }}>
            STORIES / LANG
          </label>
          <select
            value={count}
            onChange={(e) => setCount(Number(e.target.value))}
            style={{
              padding: "9px 12px",
              borderRadius: 8,
              border: "1px solid #2e374b",
              background: "#080a0f",
              color: "#fff",
              fontSize: 13,
              fontWeight: 600,
            }}
          >
            {[1, 2, 3].map((n) => (
              <option key={n} value={n}>
                {n} Story
              </option>
            ))}
          </select>
        </div>

        <label style={{ display: "inline-flex", alignItems: "center", gap: 8, fontSize: 13, color: "#cbd5e1", paddingBottom: 8, cursor: "pointer" }}>
          <input type="checkbox" checked={useCached} onChange={(e) => setUseCached(e.target.checked)} />
          Use Cached News (Fast)
        </label>

        <button
          disabled={busy}
          onClick={handleGenerate}
          style={{
            marginLeft: "auto",
            display: "inline-flex",
            alignItems: "center",
            gap: 8,
            padding: "10px 18px",
            borderRadius: 9,
            border: "none",
            background: busy ? "#334155" : "#ffd400",
            color: "#111111",
            fontWeight: 800,
            fontSize: 13,
            cursor: busy ? "not-allowed" : "pointer",
          }}
        >
          <Play size={15} /> {busy ? "Generating 9:16 Assets..." : "Generate 9:16 Preview + Reel"}
        </button>
      </section>

      {statusMsg && (
        <div
          style={{
            marginTop: 14,
            padding: "11px 14px",
            borderRadius: 10,
            background: "#171d29",
            border: "1px solid #323d52",
            fontSize: 13,
            color: "#facc15",
          }}
        >
          {statusMsg}
        </div>
      )}

      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 18, marginBottom: 16 }}>
        <button
          onClick={() => setFolderFilter("all")}
          style={{
            padding: "6px 12px",
            borderRadius: 8,
            border: "1px solid #232b3b",
            background: folderFilter === "all" ? "#e11d48" : "#11151e",
            color: "#fff",
            fontSize: 12,
            fontWeight: 700,
            cursor: "pointer",
          }}
        >
          All ({items.length})
        </button>
        {folders.map((f) => (
          <button
            key={f}
            onClick={() => setFolderFilter(f)}
            style={{
              padding: "6px 12px",
              borderRadius: 8,
              border: "1px solid #232b3b",
              background: folderFilter === f ? "#e11d48" : "#11151e",
              color: "#fff",
              fontSize: 12,
              fontWeight: 700,
              cursor: "pointer",
            }}
          >
            {f}
          </button>
        ))}
      </div>

      <section
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))",
          gap: 18,
        }}
      >
        {visibleItems.map((item) => {
          const mediaUrl = `/api/local/media/${item.rel_path}?t=${Math.floor(item.mtime)}`;
          return (
            <article
              key={item.rel_path}
              style={{
                background: "#11151e",
                border: "1px solid #232b3b",
                borderRadius: 14,
                overflow: "hidden",
                display: "flex",
                flexDirection: "column",
              }}
            >
              <div
                style={{
                  padding: "10px 12px",
                  borderBottom: "1px solid #232b3b",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  fontSize: 11,
                  fontWeight: 700,
                  color: "#cbd5e1",
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                  {item.kind === "video" ? <Film size={13} color="#ffd400" /> : <ImageIcon size={13} color="#38bdf8" />}
                  {item.folder}
                </span>
                <span style={{ color: "#94a3b8" }}>{item.kind.toUpperCase()}</span>
              </div>

              <div style={{ aspectRatio: "9 / 16", background: "#080a0f", position: "relative" }}>
                {item.kind === "video" ? (
                  <video
                    src={mediaUrl}
                    controls
                    playsInline
                    style={{ width: "100%", height: "100%", objectFit: "cover" }}
                  />
                ) : (
                  <a href={mediaUrl} target="_blank" rel="noreferrer">
                    <img
                      src={mediaUrl}
                      alt={item.name}
                      style={{ width: "100%", height: "100%", objectFit: "cover", display: "block" }}
                    />
                  </a>
                )}
              </div>

              <div
                style={{
                  padding: "10px 12px",
                  fontSize: 11.5,
                  color: "#94a3b8",
                  wordBreak: "break-all",
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                }}
              >
                {item.name.includes("_mag_") ? <Layers size={13} color="#ffd400" /> : <Sparkles size={13} color="#10b981" />}
                <span>{item.name}</span>
              </div>
            </article>
          );
        })}
      </section>
    </div>
  );
}
