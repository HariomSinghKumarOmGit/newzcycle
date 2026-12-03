-- IGnews Automator: Automatic 2-Day Data Retention Cleanup
-- Run this in Supabase SQL Editor (optional if worker is running, since worker also runs cleanup automatically).

create or replace function public.cleanup_old_data(retention_days integer default 2)
returns jsonb
language plpgsql
security definer
as $$
declare
  cutoff timestamptz := now() - make_interval(days => retention_days);
  deleted_stories integer := 0;
  deleted_posts integer := 0;
  deleted_runs integer := 0;
begin
  delete from public.stories where scraped_at < cutoff;
  get diagnostics deleted_stories = row_count;

  delete from public.generated_posts where created_at < cutoff;
  get diagnostics deleted_posts = row_count;

  delete from public.pipeline_runs where started_at < cutoff;
  get diagnostics deleted_runs = row_count;

  return jsonb_build_object(
    'cutoff', cutoff,
    'deleted_stories', deleted_stories,
    'deleted_posts', deleted_posts,
    'deleted_runs', deleted_runs
  );
end;
$$;

-- If pg_cron is enabled on your Supabase project, schedule hourly cleanup automatically.
-- On Free Tier without pg_cron, the Python worker calls cleanup_old_data(2) on every cycle.
do $$
begin
  if exists (select 1 from pg_extension where extname = 'pg_cron') then
    perform cron.unschedule('ignews-cleanup-2days')
    where exists (select 1 from cron.job where jobname = 'ignews-cleanup-2days');

    perform cron.schedule(
      'ignews-cleanup-2days',
      '0 * * * *',
      'select public.cleanup_old_data(2);'
    );
  end if;
exception
  when others then
    null;
end
$$;
