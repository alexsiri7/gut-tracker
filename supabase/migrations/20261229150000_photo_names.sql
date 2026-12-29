-- Only app-written <meal id>.jpg files directly in the user's folder may be uploaded.
alter policy "gut-tracker photos owner insert" on storage.objects
  with check (
    bucket_id = 'gut-tracker-photos'
    and name ~ ('\A' || (select auth.uid())::text || '/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.jpg\Z')
  );
