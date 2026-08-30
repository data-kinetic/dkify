-- 03_snapshot.sql — versioned, APPEND-ONLY artifact store (B023 durability).
--
-- Nick's requirement: "store it in the Postgres DB so nothing ever gets overwritten."
-- Every harness run is projected as an IMMUTABLE snapshot row; the API reads the latest
-- LIVE snapshot. A small fixture / selftest run lands in a SEPARATE snapshot (is_live=false)
-- and therefore can never overwrite or degrade the live dashboard — even if the on-disk
-- JSON files are clobbered, Postgres still holds the last good live snapshot.

create schema if not exists api;

create table if not exists ci.snapshot (
  id            serial primary key,
  run_id        text unique not null,        -- snapshot-label + universe-size + content-hash (idempotent)
  created_at    timestamptz not null default now(),
  universe_size int,
  is_live       boolean not null default true, -- fixture/selftest runs are is_live=false (never current)
  label         text
);

create table if not exists ci.artifact (
  snapshot_id int not null references ci.snapshot(id) on delete cascade,
  name        text not null,                  -- e.g. 'targets.json', 'competitors.jsonl', 'kb-chunks/pitch_x.json'
  body        jsonb not null,
  primary key (snapshot_id, name)
);
create index if not exists artifact_name_idx on ci.artifact (name);

-- the current LIVE snapshot = the most recent live run
create or replace view ci.current_snapshot as
  select * from ci.snapshot where is_live order by created_at desc, id desc limit 1;

-- the API reads every artifact from the current live snapshot (one mechanism, all endpoints)
create or replace view api.artifact_current as
  select a.name, a.body
  from ci.artifact a
  join ci.current_snapshot s on s.id = a.snapshot_id;
