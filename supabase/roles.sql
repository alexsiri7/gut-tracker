-- For the local stack only, before any migration runs: its API waits for the schemas it serves, and the
-- migrations wait for the list of who may use the app.
create schema if not exists gut_tracker;
create table if not exists gut_tracker.allowed_emails (
  entry text primary key check (entry = lower(entry) and entry ~ '^[^@[:space:]]*@[^@[:space:]]+$')
);
alter table gut_tracker.allowed_emails enable row level security;
insert into gut_tracker.allowed_emails values ('@example.com') on conflict do nothing;
