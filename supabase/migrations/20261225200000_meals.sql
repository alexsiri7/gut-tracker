-- One meal, snack or drink logged from a photo, which is at photos/<user_id>/<id>.jpg.
create table public.meals (
  -- Made by the phone, so that repeating a save cannot log the meal twice.
  id uuid primary key,
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  -- Null when the user has not named it.
  name text,
  -- Both hold only what is known to be in the meal.
  foods text[] not null default '{}',
  ingredients text[] not null default '{}',
  eaten_at timestamptz not null,
  -- The offset and the day work as in drinks.
  utc_offset_minutes smallint not null check (utc_offset_minutes between -840 and 840),
  day date not null generated always as (
    ((eaten_at at time zone 'UTC') + utc_offset_minutes * interval '1 minute')::date
  ) stored
);

alter table public.meals enable row level security;
create policy "meals owner" on public.meals to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
grant select, insert, update on public.meals to authenticated;
