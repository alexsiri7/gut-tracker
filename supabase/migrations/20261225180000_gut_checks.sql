-- One save of the gut check. A null rating was not given, which is not the same as 0 (none).
create table gut_tracker.gut_checks (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  pain smallint check (pain between 0 and 3),
  bloating smallint check (bloating between 0 and 3),
  urgency smallint check (urgency between 0 and 3),
  -- Bristol stool type. Null when no bowel movement was recorded.
  stool_type smallint check (stool_type between 1 and 7),
  checked_at timestamptz not null,
  -- The phone's offset at checked_at, and the day derived from both, as in drinks.
  utc_offset_minutes smallint not null check (utc_offset_minutes between -840 and 840),
  day date not null generated always as (
    ((checked_at at time zone 'UTC') + utc_offset_minutes * interval '1 minute')::date
  ) stored,
  check (num_nonnulls(pain, bloating, urgency, stool_type) > 0)
);

alter table gut_tracker.gut_checks enable row level security;
create policy "gut_checks owner" on gut_tracker.gut_checks to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
grant select, insert on gut_tracker.gut_checks to authenticated;
