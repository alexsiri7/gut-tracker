#!/usr/bin/env bash
# Checks a release: web/smoke.sh <app url> <release>, where <release> is the deployed web/backend/VERSION
# Needs SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY of the same environment. With SIGN_IN=google, Google
# sign-in must work there too.
set -euo pipefail
app=${1%/} release=$2

fail() {
  echo "::error::$1"
  exit 1
}

# A plain 200 could still be the previous version answering.
deadline=$((SECONDS + 600))
until curl -fsS --max-time 10 "$app/healthz" | jq -e --arg release "$release" '.version == $release' >/dev/null; do
  ((SECONDS < deadline)) || fail "$app does not serve $release after 10 minutes."
  sleep 5
done

# Railway holds its own copy of these two values.
curl -fsS --max-time 30 "$app/api/config" |
  jq -e --arg url "$SUPABASE_URL" --arg key "$SUPABASE_PUBLISHABLE_KEY" \
    '.supabaseUrl == $url and .supabasePublishableKey == $key' >/dev/null ||
  fail "$app/api/config does not give this environment's SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY as supabaseUrl and supabasePublishableKey."

status() { curl -sS --max-time 30 -o /dev/null -w '%{http_code}' "$@"; }

got=$(status "$app/api/me")
[ "$got" = 401 ] || fail "/api/me without a token answered $got, not 401."
# Only Supabase can refuse this one, so it also proves that the app reaches Supabase.
got=$(status -H 'Authorization: Bearer garbage' "$app/api/me")
[ "$got" = 401 ] || fail "/api/me with a garbage token answered $got, not 401."

got=$(status -X POST "$app/mcp")
[ "$got" = 401 ] || fail "/mcp without a token answered $got, not 401."
# Assistants refuse to connect if this is not the address they used, such as http behind the proxy.
curl -fsS --max-time 30 "$app/.well-known/oauth-authorization-server" |
  jq -e --arg app "$app" '.issuer == $app' >/dev/null ||
  fail "$app/.well-known/oauth-authorization-server does not give $app as the issuer."
diff "$(dirname "$0")/frontend/public/.well-known/assetlinks.json" \
  <(curl -fsS --max-time 30 "$app/.well-known/assetlinks.json") ||
  fail "$app/.well-known/assetlinks.json is not the one in the repository, so the Android app would show an address bar."

curl -fsS --max-time 30 -H "apikey: $SUPABASE_PUBLISHABLE_KEY" "$SUPABASE_URL/auth/v1/settings" |
  jq -e --arg sign_in "${SIGN_IN-}" \
    '(.external.google or $sign_in != "google") and (.mailer_autoconfirm | not)' >/dev/null ||
  fail "Supabase must not accept unconfirmed email addresses, and production needs Google sign-in enabled."

# A schema that the API does not serve answers 406.
got=$(status -H "apikey: $SUPABASE_PUBLISHABLE_KEY" -H 'Accept-Profile: gut_tracker' "$SUPABASE_URL/rest/v1/drinks")
[ "$got" = 401 ] || fail "Supabase's API answered $got, not 401, for drinks without a session. Is gut_tracker an exposed schema?"

echo "$app serves $release."
