-- ZENNEWS 2.0 Phase 1: Publishing Queue, Dedup & Intelligence Columns
-- Run in Supabase SQL Editor.

-- 1. Extend stories table with intelligence & dedup metadata
alter table public.stories
  add column if not exists normalized_title text default '',
  add column if not exists normalized_url text default '',
  add column if not exists entities jsonb not null default '[]'::jsonb,
  add column if not exists category text not null default 'national_news',
  add column if not exists relevance_score integer not null default 0,
  add column if not exists verification_status text not null default 'unverified'
    check (verification_status in ('verified', 'unverified', 'disputed'));

create index if not exists idx_stories_scraped_at on public.stories (scraped_at desc);
create index if not exists idx_stories_norm_url on public.stories (normalized_url);

-- 2. Smart Publishing Queue (idempotent per story_id + language + format)
create table if not exists public.publishing_queue (
  id uuid primary key default gen_random_uuid(),
  story_id text not null,
  language text not null check (language in ('en', 'hi')),
  category text not null default 'national_news',
  score integer not null default 0,
  format text not null check (format in ('reel', 'post', 'twitter_reel', 'carousel')),
  status text not null default 'approved'
    check (status in ('pending', 'approved', 'reserved', 'published', 'failed', 'held', 'skipped')),
  is_breaking boolean not null default false,
  priority integer not null default 0,
  scheduled_at timestamptz,
  reserved_at timestamptz,
  published_at timestamptz,
  instagram_media_id text default '',
  retry_count integer not null default 0,
  last_error text default '',
  payload jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (story_id, language, format)
);

create index if not exists idx_pub_queue_status_lang
  on public.publishing_queue (language, status, priority desc, score desc, created_at asc);

create index if not exists idx_pub_queue_published_at
  on public.publishing_queue (language, published_at desc);

-- Enable RLS on publishing_queue (service_role bypasses RLS automatically)
alter table public.publishing_queue enable row level security;
