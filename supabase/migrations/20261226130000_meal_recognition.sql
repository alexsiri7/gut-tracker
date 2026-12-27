alter table gut_tracker.meals
  add column portion text check (portion in ('small', 'medium', 'large')),
  add column unchecked_foods text[] not null default '{}',
  add column unchecked_ingredients text[] not null default '{}',
  add column unconfirmed_ingredients text[] not null default '{}',
  add column unchecked_name_or_portion boolean not null default false,
  add column awaiting_recognition boolean not null default false,
  add column removed_items text[] not null default '{}',
  add check (gut_tracker.is_list_of_items(foods || unchecked_foods)),
  add check (gut_tracker.is_list_of_items(
    ingredients || unchecked_ingredients || unconfirmed_ingredients)),
  add check (gut_tracker.is_list_of_items(removed_items));

comment on column gut_tracker.meals.unchecked_foods is
  'Recognised in the photo, and not yet looked at by the user.';
comment on column gut_tracker.meals.unchecked_ingredients is
  'Seen in the photo by recognition, and not yet looked at by the user.';
comment on column gut_tracker.meals.unconfirmed_ingredients is
  'Likely, but a photo cannot show them and the user has not confirmed them. Never count as eaten.';
comment on column gut_tracker.meals.unchecked_name_or_portion is
  'The name or the portion was recognised in the photo, and the user has not looked at it yet.';
comment on column gut_tracker.meals.awaiting_recognition is
  'Saved before the photo was recognised, which still has to fill this meal in.';
comment on column gut_tracker.meals.removed_items is
  'What the user removed while awaiting recognition, which must not restore it.';

create function gut_tracker.count_of(wanted text, items text[]) returns int
language sql immutable set search_path = '' as $$
  select count(*)::int from unnest(items) item where lower(item) = wanted
$$;

alter table gut_tracker.meals
  add column coffees int not null
    generated always as (gut_tracker.count_of('coffee', foods || unchecked_foods)) stored,
  add column glasses_of_water int not null
    generated always as (gut_tracker.count_of('water', foods || unchecked_foods)) stored;

comment on column gut_tracker.meals.coffees is
  'Each counts like a coffee in drinks, on the day of the meal.';
comment on column gut_tracker.meals.glasses_of_water is
  'Each counts like a glass of water in drinks, on the day of the meal.';

-- The suggestions that are neither listed nor removed, as many as a list with these has room for.
create function gut_tracker.new_items(suggested text[], listed text[], removed text[])
returns text[] language sql immutable set search_path = '' as $$
  select coalesce(array_agg(item order by place), '{}') from (
    select item, place from unnest(suggested) with ordinality as suggestion (item, place)
    where not exists (
      select from unnest(listed || removed) known where lower(known) = lower(item))
    order by place limit greatest(50 - cardinality(listed), 0)) fresh
$$;

-- Fills in a meal that awaits recognition, and keeps everything the user entered or removed. It
-- locks the meal, since the user may be editing it. Any other meal stays as it is.
create function gut_tracker.record_recognition(
  meal_id uuid, dish_name text, dish_portion text, dish_foods text[], visible text[], hidden text[]
) returns void language plpgsql set search_path = '' as $$
declare
  meal gut_tracker.meals;
begin
  select * into meal from gut_tracker.meals where id = meal_id and awaiting_recognition for update;
  if not found then return; end if;
  meal.unchecked_foods := gut_tracker.new_items(dish_foods, meal.foods, meal.removed_items);
  meal.unchecked_ingredients :=
    gut_tracker.new_items(visible, meal.ingredients, meal.removed_items);
  meal.unconfirmed_ingredients := gut_tracker.new_items(
    hidden, meal.ingredients || meal.unchecked_ingredients, meal.removed_items);
  update gut_tracker.meals set
    unchecked_name_or_portion =
      (meal.name is null and dish_name is not null)
      or (meal.portion is null and dish_portion is not null),
    name = coalesce(meal.name, dish_name),
    portion = coalesce(meal.portion, dish_portion),
    unchecked_foods = meal.unchecked_foods,
    unchecked_ingredients = meal.unchecked_ingredients,
    unconfirmed_ingredients = meal.unconfirmed_ingredients,
    awaiting_recognition = false,
    removed_items = '{}'
  where id = meal_id;
end
$$;

-- They run as the caller, who needs the first two for the generated columns and the third.
revoke execute on function
  gut_tracker.count_of, gut_tracker.new_items, gut_tracker.record_recognition from public, anon;
grant execute on function
  gut_tracker.count_of, gut_tracker.new_items, gut_tracker.record_recognition to authenticated;
