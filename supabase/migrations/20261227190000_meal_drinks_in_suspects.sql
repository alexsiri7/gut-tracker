-- Counts the coffee and water of meals like tapped ones: towards the limits of a day, and never as a
-- food. Everything else is as before.
create or replace view gut_tracker.suspects with (security_invoker) as
with checked as (
  -- Bristol type is not a symptom, so a check with nothing else does not rate the day.
  select day, bool_or(greatest(pain, bloating, urgency) >= 2) as bad
  from gut_tracker.gut_checks
  where num_nonnulls(pain, bloating, urgency) > 0
  group by day
), rated as (
  select checked.day, checked.bad or coalesce(next.bad, false) as bad
  from checked left join checked next on next.day = checked.day + 1
), items as (
  select id, day, eaten_at, item from gut_tracker.meals, unnest(foods) item
  where lower(item) not in ('coffee', 'water')
  union all
  select id, day, eaten_at, item from gut_tracker.meals, unnest(ingredients) item
), eaten as (
  select lower(item) as item, day,
    first_value(item) over (partition by lower(item) order by eaten_at desc, id, item) as name
  from items
), drunk as (
  select day, (kind = 'coffee')::int as coffees, (kind = 'water')::int as glasses_of_water
  from gut_tracker.drinks
  union all
  select day, coffees, glasses_of_water from gut_tracker.meals
), had as (
  select distinct name, day, false as of_night from eaten
  union all
  select '3 or more coffees', day, false from drunk group by day having sum(coffees) >= 3
  union all
  select '1.5 L or more of water', day, false from drunk
  group by day having sum(glasses_of_water) >= 6
  union all
  select 'Short sleep', day, true from gut_tracker.nights where minutes_asleep < 360
), compared as (
  select false as of_night, count(*) as days, count(*) filter (where bad) as bad_days from rated
  union all
  select true, count(*), count(*) filter (where bad)
  from rated join gut_tracker.nights using (day)
), with_it as (
  select name, of_night, count(*) as days, count(*) filter (where bad) as bad_days
  from had join rated using (day)
  group by name, of_night
)
select with_it.name,
  with_it.bad_days as bad_days_with, with_it.days as days_with,
  compared.bad_days - with_it.bad_days as bad_days_without,
  compared.days - with_it.days as days_without,
  least(with_it.days, compared.days - with_it.days) < 5 as too_few_days
from with_it join compared using (of_night);
