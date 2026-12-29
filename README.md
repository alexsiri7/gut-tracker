# gut-tracker
A private phone web app for logging food, drinks, gut symptoms and weekly measurements in seconds, to find likely IBS triggers.

## Android app

`android/` is the app on Play internal testing (`net.interstellarai.guttracker`). It opens
`https://gut-tracker.interstellarai.net` full screen in Chrome, as a Trusted Web Activity, so a change
to the web app needs no app release and Google sign-in works. Google refuses it in embedded web views.

- Keep the package name, the upload key (Doppler `shared`/`stg_gut_tracker`, alias `gut-tracker`) and
  the version code (commit count of main), so installed copies update in place.
- `web/frontend/public/.well-known/assetlinks.json` lists the upload key and every Play app signing
  key. If the key that signed the installed app is missing there, Chrome shows an address bar.
- On a Chromebook, ChromeOS installs and opens the web app itself instead, because of
  `web_manifest_url` in the manifest. There, Play alone updates the Android app.
- The app asks about updates before it opens the web app, because Chrome covers it afterwards. A
  downloaded update waits for the next opening, which asks to restart.

### Acceptance tests

`android/acceptance/` has tests for some of the scenarios of `openspec/specs/android-app/spec.md`,
each named after its scenario. They need a real phone, so CI only compiles them. To run them:

1. On a phone with Chrome, signed in to Google Play as an internal tester, install gut-tracker from
   Google Play. If it is already signed in, sign out in the app.
2. Connect the phone with USB debugging on and keep it unlocked.
3. Run this, and answer Google's sign-in questions on the phone within 3 minutes. Use an account
   that has logged something, or "the same data" compares two empty pages.

```sh
cd android
./gradlew :acceptance:connectedDebugAndroidTest \
  -Pandroid.testInstrumentationRunnerArguments.webApp=https://gut-tracker.interstellarai.net
```

## Web app

`web/backend/` (FastAPI) serves the API and the built `web/frontend/` (React, Vite) from one
Railway service. Supabase holds sign-in, the database and the photos; `supabase/migrations/`
defines them. The hosted Supabase projects are shared with other apps, so:

- Every table, function and other object goes in the schema `gut_tracker`. What cannot, such as a
  bucket, a storage policy, a scheduled job or a Vault secret, has `gut-tracker` in its name. Never
  change anything outside, `public` included.
- Accounts are shared too. Postgres lets in only the addresses in `gut_tracker.allowed_emails`,
  and only once Supabase has them as confirmed. Never delete an account to delete its data: that
  would delete the user's data in the other apps.
- `supabase/migrate.sh` applies migrations and keeps its own list of them. Do not use
  `supabase db push` or `supabase config push` on the hosted projects.

### Data rules

A visitor who is not signed in, or is signed in as someone else, must get no health data from any
address. Postgres and storage policies enforce that, not the backend, so:

- Every table needs row-level security, a policy on its owner that also asks
  `(select gut_tracker.caller_is_allowed())`, and an explicit grant to `authenticated`. New tables
  are closed to the API until a migration grants them. Storage policies on `gut-tracker-photos` must
  ask `(select gut_tracker.caller_is_allowed())` too, and every function or job that acts without the
  caller's policies must ask `gut_tracker.is_allowed(<user id>)`.
- Views run as their creator and skip row-level security unless made with `security_invoker`, and
  functions are callable by any signed-in user, of the other apps too, until revoked from `public`.
- Photos live in the private `gut-tracker-photos` bucket at `<user id>/<file name>`. The bucket
  accepts uploads of up to 10 MB declared `image/jpeg` without checking the content; the backend
  refuses a photo request body over 10 MB or that does not start as a JPEG. Fetch them with the
  user's session. Never make public or signed URLs: they work for anyone who has the link.
- A meal's photo is `<user id>/<meal id>.jpg`. The phone shrinks and re-encodes it before the upload,
  which also removes the location stored in it. Because other clients can upload too, the backend
  also keeps only the image and its orientation (`web/backend/jpeg.py`) from each JPEG it receives
  and each it reads from storage, and refuses anything that does not start as a JPEG (with `415`,
  and waiting recognition stops trying it), except that the full export keeps such a stored file as
  it is so an owner does not lose it. A file uploaded straight to storage keeps its metadata there,
  so anything that sends or shows a photo must get it through `Photos.read` in
  `web/backend/photos.py` (the full export: `Photos.read_for_export`).
- A meal's `foods` and `ingredients` hold only what the user entered or accepted. What recognition
  added after the save is in `unchecked_foods` and `unchecked_ingredients` until the user accepts it.
  `unconfirmed_ingredients` are likely ones that a photo cannot show: never count them as eaten.
- A coffee or glass of water in a meal counts like a tapped one. Read `coffees` and
  `glasses_of_water` of `meals` for them; the database counts the foods called `Coffee` or `Water`.
- Recognition (`web/backend/recognition.py`) sends the photo and a fixed prompt to Requesty, in the
  EU, and nothing else. Never add anything about the user, the meal or the log. It recognises at most
  8 photos at once and 200 per user per UTC day, counted in memory; a waiting meal beyond that keeps
  waiting.
- A meal saved before its photo was recognised has `awaiting_recognition`. The backend
  (`web/backend/late_recognition.py`) fills it in after the save, with the user's token. If that
  fails, it tries again when the user opens Today.
- The backend passes the user's own token, or the assistant's, on to Supabase. It never holds a
  service-role key.
- Supabase is asked about each caller, so `web/backend/limits.py` limits checks that do not let the
  caller in, counted in memory. Any new route that asks Supabase about someone not yet let in must
  take from the same allowance.
- Routes that return a user's data go on the `signed_in` router in `web/backend/main.py`. The one
  exception is `/mcp`, which takes no session: `McpEndpoint` in `web/backend/assistants.py` lets in
  only a token of an assistant that was not revoked and whose owner is allowed with a confirmed
  address.
- `web/backend/response_headers.py` sets the security headers and `Cache-Control: no-store` on
  every answer from the app and its routes (unless the answer already set `Cache-Control`), except
  the framework's fixed-text declared-length 413 and unhandled 500 sent outside added middleware.
  Anything new the pages load or connect to — another site, an inline script or style, a `data:`
  image, a worker — must be added to `page_policy`. Vite's development server does not send the
  policy, so try such a change in the built app.
- An entry stores its time and the phone's UTC offset then. Its day is derived from both, as in
  `drinks`. Go by that day, never by the server's date.
- The table of a new kind of log entry goes into `sleep_import_start`: sleep is imported from the
  first entry of any kind.
- The table of a new kind of log entry also goes into the function `log_of_days`, which assistants and
  both exports read. From there it goes into `as_log` in `web/backend/assistant_tools.py` and its
  wording into `web/backend/chat_export.py`.
- Every table with a user's data goes into the function `delete_everything`. One that holds no log
  entries also goes into `export_everything` in `web/backend/main.py`, without its secrets.
- Delete photos only through the Storage API: deleting their rows in SQL leaves the files behind.
- Suspects are counted in the view `gut_tracker.suspects`. Whatever reports them reads it with
  `web/backend/suspects.py` and never counts again, so that the counts are the same everywhere.
- An AI assistant the user approved holds a token that is no Supabase session. It only works as the
  argument of a few functions, and only while the owner is allowed (with a confirmed address):
  `read_log` and `read_suspects`, which act as its owner in a read-only transaction, and
  `assistant_owner`, which gives the owner's user id and email address. So whoever has the token can
  get those too. `gut_tracker.assistants` stores its hash. Deleting the row revokes it at once.
- Requests without a session (`anon`) can use the schema, for those functions. So revoke every new
  function from `public`: otherwise anyone can call it.
- Only Postgres acts for a user who is not there. Besides what it does for assistants, `pg_cron` runs
  `gut_tracker.refresh_sleep` every hour, which asks Google for the sleep of everyone connected who
  is still allowed. Failures are warnings in the Postgres log.
- `gut_tracker.google_health.refresh_token` is stored encrypted (sealed to its owner with the Vault
  secret `gut-tracker-google-health-token-key`), so a dump or stolen backup of the data does not
  reveal it even with the Google client secret. Someone with full control of the database can still
  open it because the hourly refresh runs there, backups made before sealing keep the plain token,
  and a signed-in user (anyone holding their session) can still open their own token through the
  Data API (`gut_tracker.own_token`, `gut_tracker.disconnect_google_health`), permanently. Only
  `gut_tracker.open_token` and `gut_tracker.own_token` open it. Never delete or change
  `gut-tracker-google-health-token-key`: if it is missing (such as after restoring into another
  project without it), create a new secret under that name first so connecting works again, and
  previously connected users must disconnect and reconnect. Until release 2 removes the temporary
  cast, reading the `refresh_token` column through the Data API also shows it opened, for the
  version that ran before; release 2 stops only that column read.

### Who may use the app

`gut_tracker.allowed_emails` holds who can use gut-tracker in an environment, and Postgres
enforces it on every path. Run these in that environment's Supabase SQL editor:

```sql
insert into gut_tracker.allowed_emails values ('new@example.com');
delete from gut_tracker.allowed_emails where entry = 'old@example.com' returning entry;
select entry from gut_tracker.allowed_emails order by entry;
```

- An entry is an address in lower case, or `@example.com` for a whole domain (without subdomains).
  Supabase must also have the user's address as confirmed.
- Every change takes effect on the next request.
- Taking someone off keeps their data, but they cannot see, export or delete it until they are put
  back. An address stays allowed while its domain is listed.

In a brand-new environment, create and fill the table before its first migration runs (the migration
refuses to run while the list is empty):

```sql
create schema if not exists gut_tracker;
create table if not exists gut_tracker.allowed_emails (
  entry text primary key check (entry = lower(entry) and entry ~ '^[^@[:space:]]*@[^@[:space:]]+$')
);
alter table gut_tracker.allowed_emails enable row level security;
insert into gut_tracker.allowed_emails values ('new@example.com');
```
- Releases migrate before they deploy, so a migration must work with the version still running.

### Run and test locally

Needs Node 24 and [uv](https://docs.astral.sh/uv/). The local Supabase stack needs no Docker.

```sh
npx supabase@3.8.0 start --runtime native
set -a; eval "$(npx supabase@3.8.0 status --env --output-format text)"; set +a

cd web/backend
uv run ruff check . && uv run ruff format --check . && uv run pytest
SUPABASE_URL=$API_URL SUPABASE_PUBLISHABLE_KEY=$PUBLISHABLE_KEY \
  uv run uvicorn main:create_app --factory --reload

cd web/frontend   # in another terminal
npm ci
npm run typecheck && npm test -- --run && npm run build
npm run dev
```

Without the stack's variables `test_isolation.py` is skipped locally; in CI it fails instead.
`supabase/roles.sql` allows `@example.com` in the local stack; a stack started before that change
must be destroyed (`npx supabase@3.8.0 stack destroy`) and started again. Google sign-in is not set
up on the local stack. The app offers to connect Google Health only when the backend has `GOOGLE_HEALTH_CLIENT_ID` and `GOOGLE_HEALTH_CLIENT_SECRET`, and recognises photos only
when it has `REQUESTY_API_KEY`. Assistants connect to the built app, not to Vite's address: build the
frontend and pass its `dist` to `create_app`, as `web/acceptance/conftest.py` does. Stop the stack with
`npx supabase@3.8.0 stop`.

### Acceptance tests

`web/acceptance/` has tests for scenarios of `chat-access`, `drink-logging`, `food-logging`,
`gut-check`, `privacy`, `sleep` and `weekly-measures` in `openspec/specs/`, and one for "Short
nights" (`suspects`). Not every scenario has one. They use the built app from outside: in a browser
as the phone, and over MCP as an assistant. A proxy (`stand_ins.py`) answers the backend's outgoing
HTTPS in place of Google and the recognition service, so nothing real is called.

With the local stack running and its variables set, as above:

```sh
(cd web/frontend && npm ci && npm run build)
(cd web/backend && uv sync)
cd web/acceptance
uv run playwright install --only-shell chromium
uv run ruff check . && uv run ruff format --check . && uv run pytest -n 4
```

A scenario marked `xfail` is specified but not implemented; the marker names the issues it waits
for. Once the scenario works, its test fails until the marker is removed. To see why a scenario
fails, add `--runxfail`.

The specs leave some things open, which the tests had to choose or leave to the implementation:

- Labels in the app and the wording of its export are in `phone.py`; the MCP address, tools, fields
  and values are in `assistant.py`. If the app does something differently, change it there, not in
  the tests.
- An entry's time comes from the phone's clock. The tests set that clock to log on earlier days.
- `refresh_sleep` in `conftest.py` runs what `pg_cron` runs every hour, with the database's requests
  sent to the stand-ins. It refreshes the users of other tests too: for them the Google stand-in
  answers 503, which must not end their connection or stop the refresh.
- Settings the backend needs for those services go in the `address` fixture in `conftest.py`.

### Release

`.github/workflows/web.yml` checks changes to `web/`, `supabase/` and the files that build and
release them. On main it then releases to staging, runs `web/smoke.sh`, and does the same for
production. Until both secrets of step 4 exist it only runs the checks. To release again, run the
workflow by hand: re-running an earlier run can repeat its checks, but its release job fails
without releasing anything.

One-time setup:

1. In each of the two shared Supabase projects, staging and production, add `gut_tracker` to the
   exposed schemas of the Data API, and that environment's app address to the allowed redirects.
   Leave the Site URL and the other apps' settings as they are.
2. Google sign-in must be enabled in the production project, and "Confirm email" must be on in both.
   Staging proves that a release migrates, starts and answers; signing in there needs a Google OAuth
   web client with the address `https://<project ref>.supabase.co/auth/v1/callback`.
3. Create one Railway project with a `web` service and `staging` and `production` environments, and
   connect no repository. In both, set the service's Dockerfile path to `web/Dockerfile`, its health
   check to `/healthz`, its region to Europe, and the variable `PORT` to `8000`, the port of its domain.
4. In the Doppler project `shared`, create one branch config for staging and one for production,
   separate from `stg_gut_tracker`, which holds the Android key. Each holds `RAILWAY_TOKEN` (a project token for that environment),
   `SUPABASE_DB_URL` (session pooler, port 5432), `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`,
   and `APP_URL` (the address users open; the release builds it into the app as
   the address it gives assistants, so it need not be copied to Railway). Copy `SUPABASE_URL` and
   `SUPABASE_PUBLISHABLE_KEY` to the Railway environment. Store a service
   token for each config as the GitHub secrets `DOPPLER_TOKEN_WEB_STG` and `DOPPLER_TOKEN_WEB_PRD`.
   For photo recognition, add a [Requesty](https://www.requesty.ai/) key as `REQUESTY_API_KEY` to
   both configs and copy it to the Railway environment too. Without it, meals are filled in by
   hand.
5. In each Supabase project's SQL editor, create and fill `gut_tracker.allowed_emails` (see
   "Who may use the app" above).
6. Run the workflow by hand and confirm that both smoke tests pass.
7. Install the app from Chrome on the phone, sign in, see both tabs, and sign out.
8. For sleep, do this once for staging and once for production:
   1. Create a Google Cloud project for nothing else, since disconnecting ends all access a user gave
      to the project. Enable the Google Health API. Set the consent screen to External, add only the
      scope `https://www.googleapis.com/auth/googlehealth.sleep.readonly`, and publish it to "In
      production": in "Testing", access ends after 7 days. It can stay unverified for up to 100 users.
   2. Create an OAuth client of type Web with the redirect `<APP_URL>/settings`. Keep its ID and
      secret in Doppler as `GOOGLE_HEALTH_CLIENT_ID` and `GOOGLE_HEALTH_CLIENT_SECRET`, and copy both
      to the Railway environment.
   3. In the Supabase SQL editor, run
      `select vault.create_secret('<ID>', 'gut-tracker-google-health-client-id')` and
      `select vault.create_secret('<secret>', 'gut-tracker-google-health-client-secret')`. The hourly
      refresh does nothing without them.
   4. On the phone, connect Google Health in Settings.

## Vulnerable dependencies

`.github/workflows/vulnerabilities.yml` looks every day for published vulnerabilities in the locked
Python and npm packages, the libraries in the Android app, the released image and the GitHub Actions.
Package scans fail when a vulnerability has a fix (in the image, only when it is high or critical);
the actions scan fails on any known advisory, with or without a fix. The log of the failed step
names the package or action (with its ref or pin) and the advisory. Update it — or replace or
remove an unfixed action — then run the workflow by hand to see that nothing is left.

- For locked packages, vulnerabilities without a fix are only listed in the log; for the image, they
  are not listed at all.
- It does not cover what only builds or tests the project and is in no Python or npm lockfile, such
  as Gradle plugins, the Node image and the Supabase CLI.
- No release waits for it.
- GitHub turns scheduled workflows off after 60 days without activity in a public repository. Turn it
  on again under Actions.
