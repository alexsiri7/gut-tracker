-- One tapped coffee, or one 250 ml glass of water.
create table gut_tracker.drinks (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  kind text not null check (kind in ('coffee', 'water')),
  had_at timestamptz not null,
  -- The phone's offset at had_at, so that readers without its clock know the local time and day.
  utc_offset_minutes smallint not null check (utc_offset_minutes between -840 and 840),
  day date not null generated always as (
    ((had_at at time zone 'UTC') + utc_offset_minutes * interval '1 minute')::date
  ) stored
);

alter table gut_tracker.drinks enable row level security;
create policy "drinks owner" on gut_tracker.drinks to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
grant select, insert, delete on gut_tracker.drinks to authenticated;
