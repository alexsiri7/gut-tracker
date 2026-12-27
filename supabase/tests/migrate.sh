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

query "drop schema if exists gut_tracker cascade;
  drop policy if exists \"gut-tracker photos owner select\" on storage.objects;
  drop policy if exists \"gut-tracker photos owner insert\" on storage.objects;
  drop policy if exists \"gut-tracker photos owner delete\" on storage.objects;
  set storage.allow_delete_query = 'true';
  delete from storage.objects where bucket_id = 'gut-tracker-photos';
  delete from storage.buckets where id = 'gut-tracker-photos';
  create table if not exists public.other_app (id int);"
trap 'query "drop table public.other_app"' EXIT
before=$(query "$others")

./migrate.sh "$url"
[ "$(query 'select count(*) from gut_tracker.migrations')" = "$(ls migrations | wc -l)" ] || fail "Not every migration was recorded."
[ "$(query "$others")" = "$before" ] || fail "The migrations changed the public schema."
[ -z "$(./migrate.sh "$url")" ] || fail "A second run applied something again."
echo "Migrated, and left the other app alone."
