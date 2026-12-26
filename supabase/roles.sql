-- For the local stack only: its API waits for the schemas it serves, before any migration runs.
create schema if not exists gut_tracker;
