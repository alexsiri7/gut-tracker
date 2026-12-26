create function gut_tracker.is_list_of_items(items text[]) returns boolean
language sql immutable set search_path = '' as $$
  select cardinality(items) <= 50
    and coalesce(
      (select bool_and(coalesce(length(item) between 1 and 100, false)) from unnest(items) item), true
    )
$$;

-- One meal, snack or drink logged from a photo, which is at gut-tracker-photos/<user_id>/<id>.jpg.
create table gut_tracker.meals (
  -- Made by the phone, so that repeating a save cannot log the meal twice.
  id uuid primary key,
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  -- Null when the user has not named it.
  name text check (length(name) between 1 and 100),
  -- Both hold only what is known to be in the meal.
  foods text[] not null default '{}',
  ingredients text[] not null default '{}',
  eaten_at timestamptz not null,
  -- The offset and the day work as in drinks.
  utc_offset_minutes smallint not null check (utc_offset_minutes between -840 and 840),
  day date not null generated always as (
    ((eaten_at at time zone 'UTC') + utc_offset_minutes * interval '1 minute')::date
  ) stored,
  -- The app reads back what is here, so nothing it would refuse may get in past it.
  check (gut_tracker.is_list_of_items(foods) and gut_tracker.is_list_of_items(ingredients))
);

alter table gut_tracker.meals enable row level security;
create policy "meals owner" on gut_tracker.meals to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
grant select, insert, update on gut_tracker.meals to authenticated;
