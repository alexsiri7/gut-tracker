-- The hosted projects are shared with other apps, so everything of this app is in its own schema
-- or carries its name. Nothing in the schema is reachable through the API until a migration
-- grants it.
create schema if not exists gut_tracker;
grant usage on schema gut_tracker to authenticated;

insert into storage.buckets (id, name, public)
  values ('gut-tracker-photos', 'gut-tracker-photos', false);

-- Photos live at <user id>/<file name>. Update and delete stay denied until something needs them.
create policy "gut-tracker photos owner select" on storage.objects for select to authenticated
  using (
    bucket_id = 'gut-tracker-photos'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );
create policy "gut-tracker photos owner insert" on storage.objects for insert to authenticated
  with check (
    bucket_id = 'gut-tracker-photos'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );
