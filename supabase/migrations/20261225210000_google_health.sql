-- A user's access to their sleep in Google Health, and the nights imported with it.
-- Extensions belong to the whole project. The other apps are not affected by these two.
create extension if not exists pg_cron;
create extension if not exists http with schema extensions;

create table gut_tracker.google_health (
  user_id uuid primary key default auth.uid() references auth.users on delete cascade,
  -- Plain text until 20261229180000_sealed_google_token.sql, which seals it and says what is protected.
  refresh_token text not null,
  -- Google no longer accepts the token: the user has to reconnect.
  refused boolean not null default false,
  imported_at timestamptz
);
alter table gut_tracker.google_health enable row level security;
create policy "google_health owner" on gut_tracker.google_health to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
grant select, insert, update, delete on gut_tracker.google_health to authenticated;

-- The main sleep that ended on a day. A day without a row is unknown.
create table gut_tracker.nights (
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  started_at timestamptz not null,
  start_utc_offset_minutes smallint not null check (start_utc_offset_minutes between -840 and 840),
  ended_at timestamptz not null,
  end_utc_offset_minutes smallint not null check (end_utc_offset_minutes between -840 and 840),
  minutes_asleep smallint not null check (minutes_asleep > 0),
  day date not null generated always as (
    ((ended_at at time zone 'UTC') + end_utc_offset_minutes * interval '1 minute')::date
  ) stored,
  primary key (user_id, day)
);
alter table gut_tracker.nights enable row level security;
create policy "nights owner" on gut_tracker.nights to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
grant select, insert, update on gut_tracker.nights to authenticated;

-- The first day to ask Google for, or null when there is nothing to import. Every kind of log entry
-- counts, so a new kind's table must be added here. Nights can reach Google days late, hence the 14.
create function gut_tracker.sleep_import_start(owner uuid default auth.uid()) returns date
language sql stable set search_path = '' as $$
  select case when first.day is not null
    then greatest(first.day, (google.imported_at at time zone 'UTC')::date - 14) end
  from gut_tracker.google_health google,
    (select least(
      (select min(day) from gut_tracker.drinks where user_id = owner),
      (select min(day) from gut_tracker.gut_checks where user_id = owner),
      (select min(day) from gut_tracker.weekly_measures where user_id = owner),
      (select min(day) from gut_tracker.meals where user_id = owner)) as day) first
  where google.user_id = owner
$$;

-- Records what Google answered to the access of `token`: the user's sleep, or null for a refusal.
-- Stores nothing if the user disconnected or connected anew while Google answered: the answer is
-- about access that is gone.
--
-- https://developers.google.com/health/data-types/sleep describes the sleep. Only a finished main
-- sleep is a night. A nap, or sleep Google is still working out, would look like a short night. Like
-- any false value, "processed" may be left out when it is false.
create function gut_tracker.record_sleep(
  token text, data_points jsonb, owner uuid default auth.uid()
) returns void language plpgsql set search_path = '' as $$
begin
  perform from gut_tracker.google_health where user_id = owner and refresh_token = token for update;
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
-- Both run as their caller, so the policies above apply to an owner that is someone else.
revoke execute on function gut_tracker.sleep_import_start, gut_tracker.record_sleep
  from public, anon;
grant execute on function gut_tracker.sleep_import_start, gut_tracker.record_sleep to authenticated;

create function gut_tracker.secret(wanted text) returns text
language sql stable set search_path = '' as $$
  select decrypted_secret from vault.decrypted_secrets where name = wanted
$$;

-- The first import, in web/backend/google_health.py, asks Google the same.
create function gut_tracker.refresh_sleep_of(
  owner uuid, token text, client_id text, client_secret text
) returns void language plpgsql set search_path = '' as $$
declare
  start date := gut_tracker.sleep_import_start(owner);
  answer extensions.http_response;
  bearer extensions.http_header[];
  query jsonb;
  points jsonb := '[]';
  page jsonb;
begin
  if start is null then return; end if;
  perform extensions.http_set_curlopt('CURLOPT_TIMEOUT', '30');
  answer := extensions.http_post('https://oauth2.googleapis.com/token',
    extensions.urlencode(jsonb_build_object('grant_type', 'refresh_token', 'refresh_token', token,
      'client_id', client_id, 'client_secret', client_secret)),
    'application/x-www-form-urlencoded');
  if answer.status = 200 then
    bearer := array[extensions.http_header('Authorization',
      'Bearer ' || (answer.content::jsonb ->> 'access_token'))];
    query := jsonb_build_object('pageSize', 25,
      'filter', format('sleep.interval.civil_end_time >= "%s"', start));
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
  elsif answer.status = 400 and answer.content::jsonb ->> 'error' = 'invalid_grant' then
    answer.status := 401;
  else
    raise exception 'Google answered % to the token request', answer.status;
  end if;
  if answer.status in (401, 403) then
    raise warning 'Google refused access to sleep: %', left(answer.content, 500);
    points := null;
  elsif answer.status <> 200 then
    raise exception 'Google Health answered %', answer.status;
  end if;
  perform gut_tracker.record_sleep(token, points, owner);
exception when others then
  -- An outage, or one user's trouble, must not stop the refresh of the others. The next run retries.
  raise warning 'sleep refresh failed: %', sqlerrm;
end
$$;

-- Commits after each user, so that no lock is held while Google answers for the next one. Postgres
-- forbids that commit in a procedure with a SET clause, so this one has none.
create procedure gut_tracker.refresh_sleep(client_id text, client_secret text)
language plpgsql as $$
declare
  connection record;
begin
  for connection in select user_id, refresh_token from gut_tracker.google_health where not refused
  loop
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

-- These act for every user, so only the scheduled job may run them.
revoke execute on routine gut_tracker.secret, gut_tracker.refresh_sleep_of,
  gut_tracker.refresh_sleep from public, anon, authenticated;

-- Hourly, so that a new night arrives within a day even after some failed runs.
select cron.schedule('gut-tracker-refresh-sleep', '17 * * * *',
  $$call gut_tracker.refresh_sleep(gut_tracker.secret('gut-tracker-google-health-client-id'),
    gut_tracker.secret('gut-tracker-google-health-client-secret'))$$);
