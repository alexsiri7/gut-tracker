-- Whether a user's meal photos may go to the outside recognition service. Without a row they may.
create table gut_tracker.photo_recognition (
  user_id uuid primary key default auth.uid() references auth.users on delete cascade,
  enabled boolean not null
);
alter table gut_tracker.photo_recognition enable row level security;
create policy "photo_recognition owner" on gut_tracker.photo_recognition to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
grant select, insert, update, delete on gut_tracker.photo_recognition to authenticated;

-- Deletes all of the caller's data but the photos, which only the Storage API can delete. Gives the
-- token of their Google Health access, if any, to revoke at Google. Every table with a user's data
-- must be added here.
create or replace function gut_tracker.delete_everything() returns setof text
language plpgsql set search_path = '' as $$
declare
  owner uuid := auth.uid();
begin
  -- First, since record_sleep locks this row before it stores nights: an import that is under way
  -- either ends before this and its nights are deleted below, or finds no row and stores nothing.
  return query delete from gut_tracker.google_health where user_id = owner returning refresh_token;
  -- The hosted projects refuse a delete without a condition, so each names the owner.
  delete from gut_tracker.assistants where user_id = owner;
  delete from gut_tracker.photo_recognition where user_id = owner;
  delete from gut_tracker.nights where user_id = owner;
  delete from gut_tracker.meals where user_id = owner;
  delete from gut_tracker.drinks where user_id = owner;
  delete from gut_tracker.gut_checks where user_id = owner;
  delete from gut_tracker.weekly_measures where user_id = owner;
end
$$;
