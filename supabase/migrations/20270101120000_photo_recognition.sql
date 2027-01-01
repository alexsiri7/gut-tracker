create table gut_tracker.photo_recognition (
  user_id uuid primary key default auth.uid() references auth.users on delete cascade,
  enabled boolean not null
);

comment on table gut_tracker.photo_recognition is
  'Whether the user lets their meal photos go to the recognition service. No row means yes.';

alter table gut_tracker.photo_recognition enable row level security;
create policy "photo_recognition owner" on gut_tracker.photo_recognition to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
grant select, insert, update, delete on gut_tracker.photo_recognition to authenticated;

create or replace function gut_tracker.delete_everything() returns setof text
language plpgsql set search_path = '' as $$
declare
  owner uuid := auth.uid();
begin
  -- First, since record_sleep locks this row before it stores nights: an import that is under way
  -- either ends before this and its nights are deleted below, or finds no row and stores nothing.
  return query select * from gut_tracker.disconnect_google_health();
  -- The hosted projects refuse a delete without a condition, so each names the owner.
  delete from gut_tracker.assistants where user_id = owner;
  delete from gut_tracker.nights where user_id = owner;
  delete from gut_tracker.meals where user_id = owner;
  delete from gut_tracker.drinks where user_id = owner;
  delete from gut_tracker.gut_checks where user_id = owner;
  delete from gut_tracker.weekly_measures where user_id = owner;
  delete from gut_tracker.photo_recognition where user_id = owner;
end
$$;
