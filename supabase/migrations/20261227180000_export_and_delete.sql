-- Lets a user take all their data out of the app, and delete it.
create policy "gut-tracker photos owner delete" on storage.objects for delete to authenticated
  using (
    bucket_id = 'gut-tracker-photos'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );

-- Every entry and night of these days, as one value, since the API cuts off long lists of rows. The
-- table of a new kind of log entry must be added here.
create function gut_tracker.log_of_days(first_day date, last_day date) returns jsonb
language sql stable set search_path = '' as $$
  select jsonb_build_object(
    'meals', (select coalesce(jsonb_agg(to_jsonb(entry)), '[]')
      from gut_tracker.meals entry where day between first_day and last_day),
    'drinks', (select coalesce(jsonb_agg(to_jsonb(entry)), '[]')
      from gut_tracker.drinks entry where day between first_day and last_day),
    'gut_checks', (select coalesce(jsonb_agg(to_jsonb(entry)), '[]')
      from gut_tracker.gut_checks entry where day between first_day and last_day),
    'weekly_measures', (select coalesce(jsonb_agg(to_jsonb(entry)), '[]')
      from gut_tracker.weekly_measures entry where day between first_day and last_day),
    'nights', (select coalesce(jsonb_agg(to_jsonb(night)), '[]')
      from gut_tracker.nights night where day between first_day and last_day))
$$;

create or replace function gut_tracker.read_log(token text, first_day date, last_day date) returns jsonb
language plpgsql stable set search_path = '' as $$
begin
  perform gut_tracker.act_for_owner(token);
  return gut_tracker.log_of_days(first_day, last_day);
end
$$;

grant delete on gut_tracker.gut_checks, gut_tracker.weekly_measures, gut_tracker.meals,
  gut_tracker.nights to authenticated;

-- Deletes all of the caller's data but the photos, which only the Storage API can delete. Gives the
-- token of their Google Health access, if any, to revoke at Google. Every table with a user's data
-- must be added here.
create function gut_tracker.delete_everything() returns setof text
language plpgsql set search_path = '' as $$
declare
  owner uuid := auth.uid();
begin
  -- First, since record_sleep locks this row before it stores nights: an import that is under way
  -- either ends before this and its nights are deleted below, or finds no row and stores nothing.
  return query delete from gut_tracker.google_health where user_id = owner returning refresh_token;
  -- The hosted projects refuse a delete without a condition, so each names the owner.
  delete from gut_tracker.assistants where user_id = owner;
  delete from gut_tracker.nights where user_id = owner;
  delete from gut_tracker.meals where user_id = owner;
  delete from gut_tracker.drinks where user_id = owner;
  delete from gut_tracker.gut_checks where user_id = owner;
  delete from gut_tracker.weekly_measures where user_id = owner;
end
$$;

revoke execute on function gut_tracker.log_of_days, gut_tracker.delete_everything from public, anon;
grant execute on function gut_tracker.log_of_days, gut_tracker.delete_everything to authenticated;
