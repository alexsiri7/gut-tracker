#!/usr/bin/env bash
# Checks a release: web/smoke.sh <app url> <commit sha>
# Needs SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY of the same environment.
set -euo pipefail
app=${1%/} sha=$2

fail() {
  echo "::error::$1"
  exit 1
}

# A plain 200 could still be the previous version answering.
deadline=$((SECONDS + 600))
until curl -fsS --max-time 10 "$app/healthz" | jq -e --arg sha "$sha" '.version == $sha' >/dev/null; do
  ((SECONDS < deadline)) || fail "$app does not serve $sha after 10 minutes."
  sleep 5
done

status() { curl -sS --max-time 30 -o /dev/null -w '%{http_code}' "$@"; }

got=$(status "$app/api/me")
[ "$got" = 401 ] || fail "/api/me without a token answered $got, not 401."
# Only Supabase can refuse this one, so it also proves that the app reaches Supabase.
got=$(status -H 'Authorization: Bearer garbage' "$app/api/me")
[ "$got" = 401 ] || fail "/api/me with a garbage token answered $got, not 401."

curl -fsS --max-time 30 -H "apikey: $SUPABASE_PUBLISHABLE_KEY" "$SUPABASE_URL/auth/v1/settings" |
  jq -e '.external.google and (.external.email | not)' >/dev/null ||
  fail "Supabase must have Google sign-in enabled and email sign-in disabled."

echo "$app serves $sha."
