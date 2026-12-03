-- IGnews Automator: Persistent Automation State & Admin/Assigned-User Notifications
-- Run this once in Supabase SQL Editor.

-- 1. Persistent Automation State (shayari sequence, music rotation, morning post date, error streak)
create table if not exists public.automation_state (
  key text primary key,
  value jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now()
);

-- 2. Persistent Error & System Notifications for Admin and Assigned Users
create table if not exists public.notifications (
  id uuid primary key default gen_random_uuid(),
  recipient_user_id uuid not null references public.profiles(id) on delete cascade,
  severity text not null default 'error' check (severity in ('info', 'warning', 'error', 'critical')),
  title text not null,
  message text not null,
  language text,
  consecutive_errors integer not null default 0,
  metadata jsonb not null default '{}'::jsonb,
  is_read boolean not null default false,
  created_at timestamptz not null default now()
);

create index if not exists idx_notifications_recipient_created
  on public.notifications (recipient_user_id, created_at desc);

-- Enable RLS
alter table public.automation_state enable row level security;
alter table public.notifications enable row level security;

-- RLS Policies
drop policy if exists "Admins view automation_state" on public.automation_state;
create policy "Admins view automation_state"
  on public.automation_state for select
  using (public.is_admin());

drop policy if exists "Users view own notifications or admin views all" on public.notifications;
create policy "Users view own notifications or admin views all"
  on public.notifications for select
  using (recipient_user_id = auth.uid() or public.is_admin());

drop policy if exists "Users mark own notifications read" on public.notifications;
create policy "Users mark own notifications read"
  on public.notifications for update
  using (recipient_user_id = auth.uid() or public.is_admin())
  with check (recipient_user_id = auth.uid() or public.is_admin());
