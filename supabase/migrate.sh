#!/usr/bin/env bash
# Applies the migrations that a database does not have yet: supabase/migrate.sh <database url>
# `supabase db push` cannot do this. The hosted projects are shared with other apps, and it keeps
# one list of migrations per project, so each app would find the other's and refuse.
set -euo pipefail
[ -n "${1-}" ] || { echo "Usage: $0 <database url>" >&2; exit 1; }
migrations=$(cd "$(dirname "$0")/migrations" && pwd)
export PGOPTIONS='--client-min-messages=warning'
sql() { psql "$url" --no-psqlrc --quiet --tuples-only --no-align -v ON_ERROR_STOP=1 "$@"; }
url=$1

sql <<'SQL'
create schema if not exists gut_tracker;
create table if not exists gut_tracker.migrations (
  name text primary key,
  applied_at timestamptz not null default now()
);
alter table gut_tracker.migrations enable row level security;
SQL

for file in "$migrations"/*.sql; do
  name=$(basename "$file" .sql)
  [ -z "$(sql -v name="$name" <<<"select 1 from gut_tracker.migrations where name = :'name'")" ] || continue
  echo "Applying $name"
  # One transaction: a migration that fails leaves nothing behind and is tried again next time.
  # Recording it first makes a second release running at once wait here, and then fail.
  sql --single-transaction -v name="$name" \
    -f <(echo "insert into gut_tracker.migrations (name) values (:'name');") -f "$file"
done
