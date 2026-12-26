-- One check-in per user and week. A null measure was skipped.
create table gut_tracker.weekly_measures (
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  weight_kg numeric(4, 1) check (weight_kg between 20 and 400),
  waist_cm numeric(4, 1) check (waist_cm between 30 and 300),
  measured_at timestamptz not null,
  -- The phone's offset at measured_at, and the day derived from both, as in drinks.
  utc_offset_minutes smallint not null check (utc_offset_minutes between -840 and 840),
  day date not null generated always as (
    ((measured_at at time zone 'UTC') + utc_offset_minutes * interval '1 minute')::date
  ) stored,
  -- The Monday of that day's week.
  week date not null generated always as (
    date_trunc(
      'week', (measured_at at time zone 'UTC') + utc_offset_minutes * interval '1 minute'
    )::date
  ) stored,
  primary key (user_id, week),
  check (num_nonnulls(weight_kg, waist_cm) > 0)
);

alter table gut_tracker.weekly_measures enable row level security;
create policy "weekly_measures owner" on gut_tracker.weekly_measures to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
grant select, insert, update on gut_tracker.weekly_measures to authenticated;
