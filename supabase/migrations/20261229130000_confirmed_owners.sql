-- Who approved the assistant with this token. No row if nobody did, they revoked it, or they have not
-- confirmed their address: until then, anyone can have signed up with it.
create or replace function gut_tracker.assistant_owner(token text) returns table (id uuid, email text)
language sql stable security definer set search_path = '' as $$
  select owner.id, coalesce(owner.email, '')
  from gut_tracker.assistants assistant join auth.users owner on owner.id = assistant.user_id
  where assistant.token_hash = sha256(convert_to(token, 'UTF8'))
    and owner.email_confirmed_at is not null
$$;
