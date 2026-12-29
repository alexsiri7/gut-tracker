-- Encrypts gut_tracker.google_health.refresh_token with a key in Vault, bound to its owner, so a
-- dump or stolen backup of the data does not reveal the token even with the Google client secret.
--
-- Not protected:
-- - Someone with full control of the database can still open tokens, since the hourly refresh runs
--   there (accepted by the owner on #55).
-- - Backups made before this migration keep the plain token (accepted by the owner on #55).
-- - A signed-in user (anyone holding their session) can still open their own token through the Data
--   API (own_token, disconnect_google_health), permanently.
--
-- Until release 2 removes the temporary cast, reading the refresh_token column through the Data API
-- also shows it opened, so that the version running before this release can still revoke it on
-- disconnect. Release 2 stops only that column read.

-- Extension belongs to the whole project. The other apps are not affected.
create extension if not exists pgcrypto with schema extensions;

select vault.create_secret(encode(extensions.gen_random_bytes(32), 'hex'),
  'gut-tracker-google-health-token-key')
where not exists (select from vault.secrets where name = 'gut-tracker-google-health-token-key');

-- Seals a refresh token with its owner's id so ciphertext cannot be opened for another user.
create function gut_tracker.seal_token(token text, owner uuid) returns text
language sql volatile set search_path = '' as $$
  select encode(extensions.pgp_sym_encrypt(owner || ' ' || token,
    gut_tracker.secret('gut-tracker-google-health-token-key'), 'cipher-algo=aes256'), 'base64')
$$;

-- Opens a token sealed for this owner, or returns null for anything it cannot open.
create function gut_tracker.open_token(sealed text, owner uuid) returns text
language plpgsql stable set search_path = '' as $$
declare
  opened text;
begin
  -- Not in the declaration, whose errors the handler below does not catch.
  opened := extensions.pgp_sym_decrypt(decode(sealed, 'base64'),
    gut_tracker.secret('gut-tracker-google-health-token-key'));
  if starts_with(opened, owner || ' ') then return substr(opened, 38); end if;
  return null;
exception when others then
  return null;
end
$$;

create function gut_tracker.own_token(sealed text) returns text
language sql stable security definer set search_path = '' as $$
  select gut_tracker.open_token(sealed, auth.uid())
$$;

create function gut_tracker.seal_google_health() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  -- An upsert fires insert and then update; checking whether it already opens avoids double-sealing.
  if gut_tracker.open_token(new.refresh_token, new.user_id) is null then
    new.refresh_token := gut_tracker.seal_token(new.refresh_token, new.user_id);
  end if;
  return new;
end
$$;

-- Temporary compatibility for the version running before this release: it disconnects with
-- DELETE ... select=refresh_token and sends the result to Google to revoke. PostgREST reads the
-- domain's cast to json when returning the column; Postgres emits a warning ("cast will be ignored
-- because the source data type is a domain") which is expected because Postgres itself does not use
-- it. Release 2 removes this domain, function, and cast.
create domain gut_tracker.sealed_token as text;

create function gut_tracker.shown_token(sealed gut_tracker.sealed_token) returns json
language sql stable set search_path = '' as $$
  select to_json(gut_tracker.own_token(sealed))
$$;

create cast (gut_tracker.sealed_token as json)
  with function gut_tracker.shown_token(gut_tracker.sealed_token) as implicit;

-- Rewrites the table so no old plain rows stay behind in its heap file.
alter table gut_tracker.google_health alter column refresh_token type gut_tracker.sealed_token
  using gut_tracker.seal_token(refresh_token, user_id);

create trigger seal_token before insert or update of refresh_token on gut_tracker.google_health
  for each row execute function gut_tracker.seal_google_health();

create function gut_tracker.disconnect_google_health() returns setof text
language plpgsql volatile set search_path = '' as $$
declare
  token text;
begin
  for token in
    delete from gut_tracker.google_health where user_id = auth.uid()
    returning gut_tracker.own_token(refresh_token)
  loop
    if token is null then
      raise warning 'the stored Google Health access cannot be opened';
    else
      return next token;
    end if;
  end loop;
end
$$;

revoke execute on function gut_tracker.seal_token, gut_tracker.open_token,
  gut_tracker.own_token, gut_tracker.seal_google_health, gut_tracker.shown_token,
  gut_tracker.disconnect_google_health from public, anon, authenticated;
grant execute on function gut_tracker.own_token, gut_tracker.disconnect_google_health
  to authenticated;
-- Temporary (removed in release 2): PostgREST inspects the cast as authenticator.
grant execute on function gut_tracker.shown_token to authenticated, authenticator;

-- Accepts either the sealed token (hourly refresh) or the plain token (backend first import).
create or replace function gut_tracker.record_sleep(
  token text, data_points jsonb, owner uuid default auth.uid()
) returns void language plpgsql set search_path = '' as $$
begin
  perform from gut_tracker.google_health where user_id = owner
    and (refresh_token = token or gut_tracker.own_token(refresh_token) = token) for update;
  if not found then return; end if;
  if data_points is null then
    update gut_tracker.google_health set refused = true where user_id = owner;
    return;
  end if;
  insert into gut_tracker.nights (user_id, started_at, start_utc_offset_minutes, ended_at,
    end_utc_offset_minutes, minutes_asleep)
  select distinct on (((ended_at at time zone 'UTC') + end_offset)::date)
    owner, started_at, extract(epoch from start_offset) / 60, ended_at,
    extract(epoch from end_offset) / 60, minutes
  from jsonb_array_elements(data_points) point,
    lateral (select
      (point #>> '{sleep,interval,startTime}')::timestamptz as started_at,
      (point #>> '{sleep,interval,startUtcOffset}')::interval as start_offset,
      (point #>> '{sleep,interval,endTime}')::timestamptz as ended_at,
      (point #>> '{sleep,interval,endUtcOffset}')::interval as end_offset,
      (point #>> '{sleep,summary,minutesAsleep}')::int as minutes,
      point #> '{sleep,metadata}' as metadata) night
  where (metadata ->> 'mainSleep')::boolean and (metadata ->> 'processed')::boolean
    and (metadata ->> 'nap')::boolean is not true and minutes > 0
  order by ((ended_at at time zone 'UTC') + end_offset)::date, minutes desc
  on conflict (user_id, day) do update set
    started_at = excluded.started_at, start_utc_offset_minutes = excluded.start_utc_offset_minutes,
    ended_at = excluded.ended_at, end_utc_offset_minutes = excluded.end_utc_offset_minutes,
    minutes_asleep = excluded.minutes_asleep;
  update gut_tracker.google_health set imported_at = now() where user_id = owner;
end
$$;

create or replace function gut_tracker.refresh_sleep_of(
  owner uuid, token text, client_id text, client_secret text
) returns void language plpgsql set search_path = '' as $$
declare
  step text := 'import start';
  start date;
  answer extensions.http_response;
  bearer extensions.http_header[];
  query jsonb;
  points jsonb := '[]';
  page jsonb;
  body jsonb;
  opened text;
  codes jsonb;
begin
  start := gut_tracker.sleep_import_start(owner);
  if start is null then return; end if;
  opened := gut_tracker.open_token(token, owner);
  if opened is null then
    raise warning 'the stored Google Health access cannot be opened';
    return;
  end if;
  step := 'token request';
  perform extensions.http_set_curlopt('CURLOPT_TIMEOUT', '30');
  answer := extensions.http_post('https://oauth2.googleapis.com/token',
    extensions.urlencode(jsonb_build_object('grant_type', 'refresh_token', 'refresh_token', opened,
      'client_id', client_id, 'client_secret', client_secret)),
    'application/x-www-form-urlencoded');
  if answer.status = 200 then
    bearer := array[extensions.http_header('Authorization',
      'Bearer ' || (answer.content::jsonb ->> 'access_token'))];
    query := jsonb_build_object('pageSize', 25,
      'filter', format('sleep.interval.civil_end_time >= "%s"', start));
    step := 'sleep request';
    loop
      answer := extensions.http(('GET',
        'https://health.googleapis.com/v4/users/me/dataTypes/sleep/dataPoints:reconcile?'
        || extensions.urlencode(query), bearer, null, null)::extensions.http_request);
      exit when answer.status <> 200;
      page := answer.content::jsonb;
      points := points || coalesce(page -> 'dataPoints', '[]');
      exit when coalesce(page ->> 'nextPageToken', '') = '';
      query := query || jsonb_build_object('pageToken', page ->> 'nextPageToken');
    end loop;
    if answer.status in (401, 403) then
      -- Keep the logged-code filter in sync with _error_codes in web/backend/google_health.py.
      begin
        body := answer.content::jsonb;
        codes := coalesce(
          jsonb_path_query_array(body, '$.error.status ? (@ like_regex "^[A-Z][A-Z0-9_]{0,63}$")')
            || jsonb_path_query_array(
              body, '$.error.details[*].reason ? (@ like_regex "^[A-Z][A-Z0-9_]{0,63}$")'
            ),
          '[]'::jsonb
        );
      exception when others then
        codes := '[]';
      end;
      raise warning 'Google refused access to sleep with % %', answer.status, codes;
      points := null;
    elsif answer.status <> 200 then
      raise warning 'Google Health answered %', answer.status;
      return;
    end if;
  elsif answer.status = 400 and answer.content::jsonb ->> 'error' = 'invalid_grant' then
    raise warning 'Google refused the refresh token (400 invalid_grant)';
    points := null;
  else
    raise warning 'Google answered % to the token request', answer.status;
    return;
  end if;
  step := 'recording';
  perform gut_tracker.record_sleep(token, points, owner);
exception when others then
  -- An outage, or one user's trouble, must not stop the refresh of the others. The next run retries.
  raise warning 'sleep refresh failed during %: %', step, sqlstate;
end
$$;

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
end
$$;
