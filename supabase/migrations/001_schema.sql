-- IGnews Automator Supabase Schema (Free Tier Compatible)
-- Run this once in Supabase SQL Editor.

create extension if not exists "pgcrypto";

-- 1. User Profiles & Roles (Admin Panel + Per-User Scraper Access)
create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  email text unique,
  full_name text,
  role text not null default 'viewer' check (role in ('admin', 'editor', 'viewer')),
  created_at timestamptz not null default now()
);

-- 2. Scrapers Registry
create table if not exists public.scrapers (
  id text primary key,
  name text not null,
  language text not null check (language in ('en', 'hi')),
  is_active boolean not null default true,
  config jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

-- 3. Per-User Scraper Permissions (managed in Admin Panel)
create table if not exists public.scraper_access (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  scraper_id text not null references public.scrapers(id) on delete cascade,
  can_run boolean not null default true,
  can_publish boolean not null default false,
  granted_at timestamptz not null default now(),
  unique (user_id, scraper_id)
);

-- 4. Extracted News Stories + Images
create table if not exists public.stories (
  id uuid primary key default gen_random_uuid(),
  story_id text not null,
  language text not null check (language in ('en', 'hi')),
  title text not null,
  summary text default '',
  url text not null,
  primary_source text default '',
  sources jsonb not null default '[]'::jsonb,
  image_url text default '',
  image_candidates jsonb not null default '[]'::jsonb,
  psychology_score integer not null default 0,
  psychology_tags jsonb not null default '[]'::jsonb,
  age_label text default 'Recent',
  scraped_at timestamptz not null default now(),
  unique (story_id, language)
);

-- 5. Generated Premium Posts & Reels
create table if not exists public.generated_posts (
  id uuid primary key default gen_random_uuid(),
  story_id text not null,
  language text not null check (language in ('en', 'hi')),
  template_name text not null,
  pillar text not null,
  kicker text not null,
  headline_top text not null,
  headline_highlight text not null,
  subheadline text default '',
  debate_cta text default '',
  caption text not null,
  ai_provider text default '',
  character_provider text default '',
  source_image_url text default '',
  music_track text default '',
  post_image_url text default '',
  reel_video_url text default '',
  ig_post_media_id text default '',
  ig_reel_media_id text default '',
  status text not null default 'generated' check (status in ('generated', 'published', 'failed', 'skipped')),
  published_at timestamptz,
  created_at timestamptz not null default now(),
  unique (story_id, language)
);

-- 6. Instagram Graph API Accounts (supports automatic 60-day token refresh)
create table if not exists public.ig_accounts (
  account_key text primary key,
  display_name text not null default '',
  language text not null check (language in ('en', 'hi')),
  ig_user_id text not null default '',
  access_token text not null default '',
  token_expires_at timestamptz,
  last_refreshed_at timestamptz,
  auto_publish boolean not null default true,
  music_mode text not null default 'auto_mood_bed',
  updated_at timestamptz not null default now()
);

-- 7. Pipeline Execution Logs
create table if not exists public.pipeline_runs (
  id uuid primary key default gen_random_uuid(),
  started_at timestamptz not null default now(),
  finished_at timestamptz,
  languages jsonb not null default '[]'::jsonb,
  processed_count integer not null default 0,
  error_count integer not null default 0,
  status text not null default 'running',
  details jsonb not null default '{}'::jsonb
);

-- Seed default EN & HI scrapers & IG accounts
insert into public.scrapers (id, name, language, is_active) values
  ('news_en', 'English: Indian & Global Juicy News', 'en', true),
  ('news_hi', 'Hindi: UP, Delhi, Haryana & India Juicy News', 'hi', true)
on conflict (id) do nothing;

insert into public.ig_accounts (account_key, display_name, language) values
  ('ig_news_en', 'English News IG', 'en'),
  ('ig_news_hi', 'Hindi News IG', 'hi')
on conflict (account_key) do nothing;

-- Enable Row Level Security (RLS)
alter table public.profiles enable row level security;
alter table public.scrapers enable row level security;
alter table public.scraper_access enable row level security;
alter table public.stories enable row level security;
alter table public.generated_posts enable row level security;
alter table public.ig_accounts enable row level security;
alter table public.pipeline_runs enable row level security;

-- Helper function to check admin role
create or replace function public.is_admin()
returns boolean language sql stable security definer as $$
  select exists (
    select 1 from public.profiles where id = auth.uid() and role = 'admin'
  );
$$;

-- RLS Policies (idempotent: safe to re-run)
drop policy if exists "Users view own profile or admin views all" on public.profiles;
create policy "Users view own profile or admin views all"
  on public.profiles for select
  using (id = auth.uid() or public.is_admin());

drop policy if exists "Admins manage profiles" on public.profiles;
create policy "Admins manage profiles"
  on public.profiles for all
  using (public.is_admin());

drop policy if exists "Users see permitted scrapers" on public.scrapers;
create policy "Users see permitted scrapers"
  on public.scrapers for select
  using (
    public.is_admin() or exists (
      select 1 from public.scraper_access sa
      where sa.scraper_id = scrapers.id and sa.user_id = auth.uid()
    )
  );

drop policy if exists "Admins manage scraper_access" on public.scraper_access;
create policy "Admins manage scraper_access"
  on public.scraper_access for all
  using (public.is_admin());

drop policy if exists "Users read stories for permitted languages" on public.stories;
create policy "Users read stories for permitted languages"
  on public.stories for select
  using (
    public.is_admin() or exists (
      select 1 from public.scraper_access sa
      join public.scrapers sc on sc.id = sa.scraper_id
      where sa.user_id = auth.uid() and sc.language = stories.language
    )
  );

drop policy if exists "Users read generated posts for permitted languages" on public.generated_posts;
create policy "Users read generated posts for permitted languages"
  on public.generated_posts for select
  using (
    public.is_admin() or exists (
      select 1 from public.scraper_access sa
      join public.scrapers sc on sc.id = sa.scraper_id
      where sa.user_id = auth.uid() and sc.language = generated_posts.language
    )
  );

drop policy if exists "Admins manage ig_accounts and runs" on public.ig_accounts;
create policy "Admins manage ig_accounts and runs"
  on public.ig_accounts for all using (public.is_admin());

drop policy if exists "Authenticated users view pipeline runs" on public.pipeline_runs;
create policy "Authenticated users view pipeline runs"
  on public.pipeline_runs for select using (auth.uid() is not null);

-- Auto-create profile row on signup (first user becomes admin automatically!)
create or replace function public.handle_new_user()
returns trigger language plpgsql security definer as $$
declare
  user_count integer;
begin
  select count(*) into user_count from public.profiles;
  insert into public.profiles (id, email, full_name, role)
  values (
    new.id,
    new.email,
    coalesce(new.raw_user_meta_data->>'full_name', split_part(new.email, '@', 1)),
    case when user_count = 0 then 'admin' else 'viewer' end
  )
  on conflict (id) do nothing;
  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

-- Public temporary Storage bucket for Instagram Graph API image_url / video_url
insert into storage.buckets (id, name, public)
values ('ig-media', 'ig-media', true)
on conflict (id) do nothing;
