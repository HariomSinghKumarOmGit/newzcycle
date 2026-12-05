-- ZENNEWS 2.0 Module 6: Performance Analytics & Feedback Engine
-- Run in Supabase SQL Editor.

create table if not exists public.post_analytics (
  id uuid primary key default gen_random_uuid(),
  story_id text not null,
  language text not null check (language in ('en', 'hi')),
  category text not null default 'national_news',
  format text not null default 'reel',
  instagram_media_id text not null unique,
  reach integer not null default 0,
  plays integer not null default 0,
  avg_watch_time_ms integer not null default 0,
  shares integer not null default 0,
  saves integer not null default 0,
  likes integer not null default 0,
  comments integer not null default 0,
  share_rate numeric(8,4) not null default 0,
  recorded_at timestamptz not null default now()
);

create index if not exists idx_post_analytics_lang_cat
  on public.post_analytics (language, category, recorded_at desc);

create table if not exists public.account_analytics (
  id uuid primary key default gen_random_uuid(),
  language text not null check (language in ('en', 'hi')),
  metric_date date not null,
  followers_count integer not null default 0,
  followers_gained integer not null default 0,
  profile_visits integer not null default 0,
  follow_conversion numeric(8,4) not null default 0,
  category_weights jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (language, metric_date)
);

alter table public.post_analytics enable row level security;
alter table public.account_analytics enable row level security;
