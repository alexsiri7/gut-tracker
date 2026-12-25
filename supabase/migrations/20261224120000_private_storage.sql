-- No table or view in public is reachable through the API until a migration grants it.
alter default privileges for role postgres in schema public
  revoke all on tables from anon, authenticated;

insert into storage.buckets (id, name, public) values ('photos', 'photos', false);

-- Photos live at <user id>/<file name>. Update and delete stay denied until something needs them.
create policy "photos owner select" on storage.objects for select to authenticated
  using (bucket_id = 'photos' and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "photos owner insert" on storage.objects for insert to authenticated
  with check (bucket_id = 'photos' and (storage.foldername(name))[1] = (select auth.uid())::text);
