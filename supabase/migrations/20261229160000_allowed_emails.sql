-- Who may use the app. An entry is an address, or a whole domain such as @example.com.
create table if not exists gut_tracker.allowed_emails (
  entry text primary key check (entry = lower(entry) and entry ~ '^[^@[:space:]]*@[^@[:space:]]+$')
);
alter table gut_tracker.allowed_emails enable row level security;

do $$ begin
  if not exists (select from gut_tracker.allowed_emails) then
    raise exception
      'Nobody could use the app: fill gut_tracker.allowed_emails first (README.md, "Who may use the app")';
  end if;
end $$;

create function gut_tracker.is_allowed(account uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (
    select from auth.users person join gut_tracker.allowed_emails allowed
      on lower(person.email) = allowed.entry
      or starts_with(allowed.entry, '@')
        and right(lower(person.email), length(allowed.entry)) = allowed.entry
    where person.id = account and person.email_confirmed_at is not null)
$$;
create function gut_tracker.caller_is_allowed() returns boolean
language sql stable security definer set search_path = '' as $$
  select gut_tracker.is_allowed(auth.uid())
$$;
revoke execute on function gut_tracker.is_allowed from public, anon, authenticated;
revoke execute on function gut_tracker.caller_is_allowed from public, anon;
grant execute on function gut_tracker.caller_is_allowed to authenticated;

alter policy "drinks owner" on gut_tracker.drinks
  using (user_id = (select auth.uid()) and (select gut_tracker.caller_is_allowed()))
  with check (user_id = (select auth.uid()) and (select gut_tracker.caller_is_allowed()));
alter policy "gut_checks owner" on gut_tracker.gut_checks
  using (user_id = (select auth.uid()) and (select gut_tracker.caller_is_allowed()))
  with check (user_id = (select auth.uid()) and (select gut_tracker.caller_is_allowed()));
alter policy "weekly_measures owner" on gut_tracker.weekly_measures
  using (user_id = (select auth.uid()) and (select gut_tracker.caller_is_allowed()))
  with check (user_id = (select auth.uid()) and (select gut_tracker.caller_is_allowed()));
alter policy "meals owner" on gut_tracker.meals
  using (user_id = (select auth.uid()) and (select gut_tracker.caller_is_allowed()))
  with check (user_id = (select auth.uid()) and (select gut_tracker.caller_is_allowed()));
alter policy "google_health owner" on gut_tracker.google_health
  using (user_id = (select auth.uid()) and (select gut_tracker.caller_is_allowed()))
  with check (user_id = (select auth.uid()) and (select gut_tracker.caller_is_allowed()));
alter policy "nights owner" on gut_tracker.nights
  using (user_id = (select auth.uid()) and (select gut_tracker.caller_is_allowed()))
  with check (user_id = (select auth.uid()) and (select gut_tracker.caller_is_allowed()));
alter policy "assistants owner" on gut_tracker.assistants
  using (user_id = (select auth.uid()) and (select gut_tracker.caller_is_allowed()))
  with check (user_id = (select auth.uid()) and (select gut_tracker.caller_is_allowed()));

alter policy "gut-tracker photos owner select" on storage.objects
  using (
    bucket_id = 'gut-tracker-photos'
    and (storage.foldername(name))[1] = (select auth.uid())::text
    and (select gut_tracker.caller_is_allowed())
  );
alter policy "gut-tracker photos owner insert" on storage.objects
  with check (
    bucket_id = 'gut-tracker-photos'
    and name ~ ('\A' || (select auth.uid())::text || '/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.jpg\Z')
    and (select gut_tracker.caller_is_allowed())
  );
alter policy "gut-tracker photos owner delete" on storage.objects
  using (
    bucket_id = 'gut-tracker-photos'
    and (storage.foldername(name))[1] = (select auth.uid())::text
    and (select gut_tracker.caller_is_allowed())
  );

create or replace function gut_tracker.connect_assistant(code text) returns text
language sql security definer set search_path = '' as $$
  with new as (
    select replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '') as token
  )
  update gut_tracker.assistants
  set code_hash = null, token_hash = sha256(convert_to(new.token, 'UTF8'))
  from new
  where code_hash = sha256(convert_to(code, 'UTF8'))
    and approved_at > now() - interval '10 minutes'
    and gut_tracker.is_allowed(user_id)
  returning new.token
$$;

create or replace function gut_tracker.assistant_owner(token text) returns table (id uuid, email text)
language sql stable security definer set search_path = '' as $$
  select owner.id, coalesce(owner.email, '')
  from gut_tracker.assistants assistant join auth.users owner on owner.id = assistant.user_id
  where assistant.token_hash = sha256(convert_to(token, 'UTF8'))
    and gut_tracker.is_allowed(owner.id)
$$;

create or replace procedure gut_tracker.refresh_sleep(client_id text, client_secret text)
language plpgsql as $$
declare
  connection record;
begin
  for connection in select user_id, refresh_token from gut_tracker.google_health where not refused
  loop
    -- Asked for each, since the list can change while Google answers for the ones before.
    continue when not gut_tracker.is_allowed(connection.user_id);
    if client_id is null or client_secret is null then
      raise warning 'no sleep refresh: the Google Health client is not in the Vault';
      return;
    end if;
    perform gut_tracker.refresh_sleep_of(
      connection.user_id, connection.refresh_token, client_id, client_secret);
    commit;
  end loop;
end
$$;
