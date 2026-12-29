#!/usr/bin/env bash
# Checks migrate.sh against the running local stack (README.md, "Run and test locally"), as if this
# app came to a project that another app already uses. Removes what the stack's own start created.
set -euo pipefail
export PGOPTIONS="--client-min-messages=warning"
cd "$(dirname "$0")/.."
url=${DB_URL:?Set the variables of the local stack first}
case $url in
  *@127.0.0.1:* | *@localhost:*) ;;
  *) echo "This deletes everything of gut-tracker, so it only runs on a local stack." >&2; exit 1 ;;
esac
query() { psql "$url" --no-psqlrc --quiet --tuples-only --no-align -v ON_ERROR_STOP=1 -c "$1"; }
fail() { echo "::error::$1"; exit 1; }
# What the other app can see of its own: its tables, their grants, and what new tables would get.
others="select relname, relacl::text from pg_class where relnamespace = 'public'::regnamespace
  union all select 'default for ' || defaclobjtype::text, defaclacl::text from pg_default_acl
    where defaclnamespace = 'public'::regnamespace order by 1, 2"

upgrade_user='00000000-0000-4000-8000-000000000055'
before_seal=$(mktemp -d)
cleanup() {
  rm -rf "$before_seal"
  query "delete from auth.users where id = '$upgrade_user';
    drop table if exists public.other_app;"
}
trap cleanup EXIT

query "drop schema if exists gut_tracker cascade;
  drop policy if exists \"gut-tracker photos owner select\" on storage.objects;
  drop policy if exists \"gut-tracker photos owner insert\" on storage.objects;
  drop policy if exists \"gut-tracker photos owner delete\" on storage.objects;
  set storage.allow_delete_query = 'true';
  delete from storage.objects where bucket_id = 'gut-tracker-photos';
  delete from storage.buckets where id = 'gut-tracker-photos';
  delete from vault.secrets where name = 'gut-tracker-google-health-token-key';
  create table if not exists public.other_app (id int);"
before=$(query "$others")

# Apply only migrations before sealing, store a plain token, then migrate to the latest.
mkdir "$before_seal/migrations"
cp migrate.sh "$before_seal/"
for file in migrations/*.sql; do
  [[ $file == *_sealed_google_token.sql ]] && break
  cp "$file" "$before_seal/migrations/"
done
if refusal=$("$before_seal/migrate.sh" "$url" 2>&1); then fail "It migrated without a list of who may use the app."; fi
grep -q 'fill gut_tracker.allowed_emails first' <<<"$refusal" || fail "It failed for another reason: $refusal"
# What the operator does then, for the local stack.
psql "$url" --no-psqlrc --quiet -v ON_ERROR_STOP=1 -f roles.sql
"$before_seal/migrate.sh" "$url"
query "insert into auth.users (id, email) values ('$upgrade_user', 'sealed@example.com')
    on conflict do nothing;
  insert into gut_tracker.google_health (user_id, refresh_token)
    values ('$upgrade_user', 'stored-before');"
[ "$(query "select refresh_token::text from gut_tracker.google_health where user_id = '$upgrade_user'")" = "stored-before" ] \
  || fail "Pre-sealing setup did not leave a plain token stored."

./migrate.sh "$url"
[ "$(query "select refresh_token::text not like '%stored-before%'
    and gut_tracker.open_token(refresh_token, user_id) = 'stored-before'
  from gut_tracker.google_health where user_id = '$upgrade_user'")" = "t" ] \
  || fail "Existing Google Health token was not sealed on migration."
query "delete from auth.users where id = '$upgrade_user'"

[ "$(query 'select count(*) from gut_tracker.migrations')" = "$(ls migrations | wc -l)" ] || fail "Not every migration was recorded."
[ "$(query "$others")" = "$before" ] || fail "The migrations changed the public schema."
[ -z "$(./migrate.sh "$url")" ] || fail "A second run applied something again."
echo "Migrated, and left the other app alone."
