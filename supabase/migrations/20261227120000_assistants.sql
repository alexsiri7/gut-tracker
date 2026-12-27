-- AI assistants that the user approved to read the log over MCP. An assistant holds a random token
-- that the API does not know as a session. It opens only the functions below that take a token: they
-- give the owner's log, sleep and suspects, and the owner's id and email address.
create table gut_tracker.assistants (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  -- Chosen by the assistant.
  name text not null check (length(name) between 1 and 100),
  approved_at timestamptz not null default now(),
  -- Of the code that the approval gave out, until the assistant exchanges it for its token.
  code_hash bytea unique,
  token_hash bytea unique,
  connected boolean not null generated always as (token_hash is not null) stored
);
alter table gut_tracker.assistants enable row level security;
create policy "assistants owner" on gut_tracker.assistants to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
-- Not the hashes, and not when it was approved, on which the time limit of the code depends.
grant select (id, user_id, name, approved_at, connected), insert (name, code_hash), delete
  on gut_tracker.assistants to authenticated;

-- Exchanges a code for the assistant's token. Null if it was used before, is too old or unknown.
create function gut_tracker.connect_assistant(code text) returns text
language sql security definer set search_path = '' as $$
  with new as (
    select replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '') as token
  )
  update gut_tracker.assistants
  set code_hash = null, token_hash = sha256(convert_to(new.token, 'UTF8'))
  from new
  where code_hash = sha256(convert_to(code, 'UTF8'))
    and approved_at > now() - interval '10 minutes'
  returning new.token
$$;

-- Who approved the assistant with this token. No row if nobody did, or they revoked it.
create function gut_tracker.assistant_owner(token text) returns table (id uuid, email text)
language sql stable security definer set search_path = '' as $$
  select owner.id, coalesce(owner.email, '')
  from gut_tracker.assistants assistant join auth.users owner on owner.id = assistant.user_id
  where assistant.token_hash = sha256(convert_to(token, 'UTF8'))
$$;

-- Makes the rest of the transaction run as the assistant's owner, so that the policies apply as they
-- do for the owner's phone. Postgres forbids that change of role in a security definer function.
create function gut_tracker.act_for_owner(token text) returns void
language plpgsql stable set search_path = '' as $$
declare
  owner uuid := (select id from gut_tracker.assistant_owner(token));
begin
  if owner is null then
    -- The API answers 401 to this.
    raise sqlstate 'PT401' using message = 'This assistant has no access';
  end if;
  perform set_config('request.jwt.claims',
    json_build_object('sub', owner, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
end
$$;

-- The API runs a stable function in a read-only transaction, so the next two can change nothing.

-- Every entry and night of these days, as one value, since the API cuts off long lists of rows. The
-- table of a new kind of log entry must be added here.
create function gut_tracker.read_log(token text, first_day date, last_day date) returns jsonb
language plpgsql stable set search_path = '' as $$
begin
  perform gut_tracker.act_for_owner(token);
  return jsonb_build_object(
    'meals', (select coalesce(jsonb_agg(to_jsonb(entry)), '[]')
      from gut_tracker.meals entry where day between first_day and last_day),
    'drinks', (select coalesce(jsonb_agg(to_jsonb(entry)), '[]')
      from gut_tracker.drinks entry where day between first_day and last_day),
    'gut_checks', (select coalesce(jsonb_agg(to_jsonb(entry)), '[]')
      from gut_tracker.gut_checks entry where day between first_day and last_day),
    'weekly_measures', (select coalesce(jsonb_agg(to_jsonb(entry)), '[]')
      from gut_tracker.weekly_measures entry where day between first_day and last_day),
    'nights', (select coalesce(jsonb_agg(to_jsonb(night)), '[]')
      from gut_tracker.nights night where day between first_day and last_day));
end
$$;

create function gut_tracker.read_suspects(token text) returns setof gut_tracker.suspects
language plpgsql stable set search_path = '' as $$
begin
  perform gut_tracker.act_for_owner(token);
  return query select * from gut_tracker.suspects;
end
$$;

-- The backend has no session of the owner when an assistant asks, so it calls these as anon.
revoke execute on function gut_tracker.connect_assistant, gut_tracker.assistant_owner,
  gut_tracker.act_for_owner, gut_tracker.read_log, gut_tracker.read_suspects from public;
grant usage on schema gut_tracker to anon;
grant execute on function gut_tracker.connect_assistant, gut_tracker.assistant_owner,
  gut_tracker.act_for_owner, gut_tracker.read_log, gut_tracker.read_suspects to anon;
