-- Logs status codes and SQLSTATEs instead of raw response bodies or error text.
create or replace function gut_tracker.refresh_sleep_of(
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
    raise warning 'Google answered % to the token request', answer.status;
    return;
  end if;
  if answer.status in (401, 403) then
    raise warning 'Google refused access to sleep with %', answer.status;
    points := null;
  elsif answer.status <> 200 then
    raise warning 'Google Health answered %', answer.status;
    return;
  end if;
  perform gut_tracker.record_sleep(token, points, owner);
exception when others then
  -- An outage, or one user's trouble, must not stop the refresh of the others. The next run retries.
  raise warning 'sleep refresh failed: %', sqlstate;
end
$$;
