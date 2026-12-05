# IGnews Automator — 100% Free-Tier Cloud Hindi & English News Pipeline

Automated cycled pipeline that scrapes Indian & Global news (with real event photos), rewrites viral Hindi & English headlines via free-tier AI (`Gemini 3.8 Flash` / `Groq`), generates dark-studio foreground characters (`Pollinations.ai` / `HuggingFace FLUX` / `Cloudflare Workers AI` / SVG fallback), renders faded-edge 4:5 Instagram Posts & 9:16 Reels via HTML/CSS + Playwright, mixes copyright-safe mood-matched background music into Reel MP4s, and publishes directly via the Meta Instagram Graph API for months without intervention.

## Folder Structure

- `worker/` — Cloud Python pipeline (`news_extractor.py`, `ai_director.py`, `post_renderer.py`, `music_and_reel.py`, `ig_publisher.py`, `supabase_store.py`, `pipeline.py`, `server.py`)
- `web/` — Next.js App Router Dashboard & Admin Panel for **Vercel Free Hobby Plan**
- `supabase/migrations/001_schema.sql` — Postgres schema + RLS policies + `ig-media` public temp Storage bucket
- `.github/workflows/autopilot.yml` — **100% Free GitHub Actions Cron** (spaced Smart Scheduler every 2h 4:00 AM–10:00 PM IST, quiet hours 12:00 AM–4:00 AM IST, daily 6:00 PM IST 6-slide magazine carousel + `workflow_dispatch` / `repository_dispatch`)
- `Dockerfile`, `render.yaml`, `railway.json` — One-click cloud worker deployment on **Render Free Tier** or **Railway**

## 100% Free Cloud Deployment Guide (Runs for Months Unattended)

### 1. Supabase (Free Tier Database, Auth & Temp 1 GB Storage)
1. Create a free Supabase project and run [`supabase/migrations/001_schema.sql`](supabase/migrations/001_schema.sql) in the SQL Editor.
2. Copy `SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, and `SUPABASE_SERVICE_ROLE_KEY`.
3. Temp rendered images/Reels are uploaded to the `ig-media` bucket for Instagram Graph API ingestion and **automatically deleted immediately after publishing** (`CLEANUP_STORAGE_AFTER_PUBLISH=true`), keeping storage near 0 MB.

### 2. Vercel (Free Hobby Plan — Dashboard + Admin Panel)
1. Import this repo on Vercel with Root Directory set to `web`.
2. Add env vars from `web/.env.local.example`.
3. Sign up once on your deployed URL — the first user is automatically promoted to `admin` by the SQL trigger, unlocking the **Admin Panel** (per-user `news_en` / `news_hi` permissions and IG connection settings).

### 3. Worker Execution (GitHub Actions Cron + Render/Railway)
- **GitHub Actions (Recommended for $0 forever):** Add your secrets (`GEMINI_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `META_APP_ID`, `META_APP_SECRET`, `IG_EN_USER_ID`, `IG_EN_ACCESS_TOKEN`, `IG_HI_USER_ID`, `IG_HI_ACCESS_TOKEN`) to GitHub Repository Secrets. `.github/workflows/autopilot.yml` schedules spaced Smart Scheduler runs every 2 hours from 4:00 AM to 10:00 PM IST (`:02` IST, quiet 12 AM–4 AM IST, enforcing 4 Reels + 2 Posts + 1 Carousel + 2 X Reels/day per language) plus a daily 6:00 PM IST carousel, and can also be triggered on exact schedule via `/api/cron/autopilot?secret=<CRON_SECRET>` (from an external cron like cron-job.org using `GITHUB_REPO` + `GITHUB_TOKEN` on Vercel).
- **Render / Railway (Optional instant webhook):** Deploy the root `Dockerfile` using `render.yaml` or `railway.json` and point Vercel's `WORKER_URL` + `WORKER_SECRET` to it.

### 4. Instagram Graph API + Auto-Music Note
- Meta's official Graph API publishes Reels (`media_type=REELS`) using the audio track **baked directly into the MP4** (`music_and_reel.py` automatically cycles custom `.mp3`/`.wav` files placed in `worker/music/<pillar>/` or synthesizes clean royalty-free broadcast beds).
- When `META_APP_ID` and `META_APP_SECRET` are provided, `ig_publisher.py` automatically exchanges/refreshes 60-day long-lived tokens whenever `< 20 days` remain and persists the refreshed token in Supabase `ig_accounts`.

## Run Locally Right Now
```bash
cd worker
python3 pipeline.py --lang all --count 2 --no-publish
```
Outputs land in `output_samples/en/` and `output_samples/hi/`.
