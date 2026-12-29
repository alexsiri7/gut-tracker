-- An assistant's access ends 90 days after its approval, also for those approved before this. The user
-- sees when it ends and when the assistant last used it.
alter table gut_tracker.assistants
  -- Null if it was not used since this was added.
  add column last_used_at timestamptz,
  -- In UTC, since a generated column cannot depend on the session's time zone.
  add column access_ends_at timestamptz not null generated always as
    ((approved_at at time zone 'UTC' + interval '90 days') at time zone 'UTC') stored;
grant select (last_used_at, access_ends_at) on gut_tracker.assistants to authenticated;

-- Who approved the assistant with this token, which this records as used now. No row if nobody did,
-- they revoked it, its access has ended, or they have not confirmed their address: until then, anyone
-- can have signed up with it. Every way to use a token must ask this.
create or replace function gut_tracker.assistant_owner(token text) returns table (id uuid, email text)
language sql volatile security definer set search_path = '' as $$
  update gut_tracker.assistants assistant
  set last_used_at = now()
  from auth.users owner
  where owner.id = assistant.user_id
    and assistant.token_hash = sha256(convert_to(token, 'UTF8'))
    and assistant.access_ends_at > now()
    and owner.email_confirmed_at is not null
  returning owner.id, coalesce(owner.email, '')
$$;

-- Makes the rest of the transaction read-only and run as the assistant's owner, so that the policies
-- apply as they do for the owner's phone. Postgres forbids that change of role in a security definer
-- function.
create or replace function gut_tracker.act_for_owner(token text) returns void
language plpgsql volatile set search_path = '' as $$
declare
  owner uuid := (select id from gut_tracker.assistant_owner(token));
begin
  if owner is null then
    -- The API answers 401 to this.
    raise sqlstate 'PT401' using message = 'This assistant has no access';
  end if;
  -- Postgres refuses to turn this off again in the same transaction.
  perform set_config('transaction_read_only', 'on', true);
  perform set_config('request.jwt.claims',
    json_build_object('sub', owner, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
end
$$;

-- The API runs a stable function in a read-only transaction, in which the use could not be recorded.
-- act_for_owner makes the rest of it read-only.
alter function gut_tracker.read_log(text, date, date) volatile;
alter function gut_tracker.read_suspects(text) volatile;
