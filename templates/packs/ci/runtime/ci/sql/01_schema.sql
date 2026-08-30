-- dk-customer-intelligence — canonical Postgres model (B003).
-- The harness materializes a pinned snapshot into this read model; the dashboard/BI/CRM read it.
-- Provenance is first-class: every fact table carries source + confidence + as_of_date.
-- Mirrors the .rwd integrity discipline + the dk-data-FE score_factors/score_history pattern.

create schema if not exists ci;   -- canonical entities
create schema if not exists api;  -- read views the backend serves

-- ── company / molecule spine ────────────────────────────────────────────────
create table ci.company (
  id            bigserial primary key,
  ticker        text unique,
  cik           text,                       -- SEC EDGAR CIK (10-digit, zero-padded)
  name          text not null,
  hq_country    text not null,
  created_at    timestamptz not null default now()
);

create table ci.molecule (
  id               bigserial primary key,
  company_id       bigint not null references ci.company(id),
  inn              text not null,           -- international nonproprietary name
  brand            text,
  therapeutic_area text,
  modality         text,
  target_moa       text,
  lifecycle_stage  text,                    -- Launch..LoE
  unique (company_id, inn)
);

create table ci.indication (
  id           bigserial primary key,
  molecule_id  bigint not null references ci.molecule(id),
  name         text not null,
  icd10        text
);

-- ── LOE / launch events ─────────────────────────────────────────────────────
create table ci.loe_event (
  id            bigserial primary key,
  molecule_id   bigint not null references ci.molecule(id),
  loe_date      date,
  months_to_loe integer,
  basis         text,                       -- patent | exclusivity | settlement | biosimilar
  source        text not null,              -- Orange Book / Purple Book / 10-K risk factor
  label         text not null default 'CONFIRMED'
);

create table ci.launch (
  id           bigserial primary key,
  molecule_id  bigint not null references ci.molecule(id),
  launch_date  date,
  months_to_launch integer,
  source       text not null,
  label        text not null default 'CONFIRMED'
);

-- ── market (anchor-first; revenue-at-risk or TAM), competitors, signals ─────
create table ci.market (
  id           bigserial primary key,
  molecule_id  bigint not null references ci.molecule(id),
  kind         text not null,              -- revenue_at_risk | tam | sam | som | market_share
  value_usd_m  numeric,                    -- NULL for fraction-typed (share)
  value_fraction numeric,
  basis        text,                       -- net | gross ; geography ; currency
  source       text not null,              -- SEC accession / WCIT url
  as_of_date   date,
  confidence   integer,                    -- 0..100 headline
  label        text not null               -- CONFIRMED | CONSENSUS | ESTIMATED | UNVERIFIED | GAP
);

create table ci.competitor (
  id            bigserial primary key,
  molecule_id   bigint not null references ci.molecule(id),
  comp_molecule text not null,
  sponsor       text,
  phase         text,
  moa           text,
  trial_ids     text,
  threat        text check (threat in ('H','M','L')),
  source        text not null
);

create table ci.signal (
  id           bigserial primary key,
  molecule_id  bigint not null references ci.molecule(id),
  kind         text,                        -- news | press | pipeline | label
  headline     text,
  url          text,
  retrieved_at date
);

-- ── people: KOLs and buyers (distinct kinds on one table) ───────────────────
create table ci.person (
  id           bigserial primary key,
  name         text not null,
  institution  text,
  country      text,
  kind         text not null check (kind in ('kol','buyer')),
  role         text,                        -- PI/chair/author  | buyer decision-driver
  h_index      integer,
  influence    text,                        -- Critical|High|Med
  unique (name, institution, kind)
);

create table ci.publication (
  id           bigserial primary key,
  person_id    bigint not null references ci.person(id),
  pmid         text,
  doi          text,
  title        text,
  journal      text,
  year         integer,
  citation_count integer
);

-- ── sales layer (net-new vs BL; B015/B020 land here) ────────────────────────
create table ci.account (
  id           bigserial primary key,
  company_id   bigint not null references ci.company(id),
  owner        text,
  stage        text,                        -- sales stage
  unique (company_id)
);

-- idempotent external-id ↔ internal-key back-link (B015 HubSpot)
create table ci.crm_link (
  id                 bigserial primary key,
  internal_kind      text not null,         -- company | drug | contact | molecule | person | account
  internal_id        text not null,         -- stable external key (ci_ticker | ci_target_id | ci_person_key)
  hubspot_object_type text not null,
  hubspot_object_id  text not null,
  last_synced_at     timestamptz,
  unique (internal_kind, internal_id, hubspot_object_type)
);

create table ci.engagement (
  id           bigserial primary key,
  account_id   bigint references ci.account(id),
  person_id    bigint references ci.person(id),
  kind         text,
  occurred_on  date,
  notes        text
);

-- the BL service catalog the pitch maps to (B011)
create table ci.bl_service (
  id           bigserial primary key,
  name         text unique not null,
  status       text not null check (status in ('live','coming')),
  buyer        text,
  description  text
);

-- ── ranking + provenance (dk-data-FE pattern) ──────────────────────────────
create table ci.target_score (
  id           bigserial primary key,
  molecule_id  bigint not null references ci.molecule(id),
  snapshot     text not null,
  composite    integer not null,
  tier         text not null check (tier in ('A','B','C','D','E')),
  timing       integer, market integer, competition integer, propensity integer,
  confidence   integer,
  ranked_at    timestamptz not null default now(),
  unique (molecule_id, snapshot)
);

create table ci.score_factor (
  id              bigserial primary key,
  target_score_id bigint not null references ci.target_score(id) on delete cascade,
  domain          text not null,
  raw_value       text,
  points          integer,
  max_points      integer,
  confidence      text,                      -- H|M|L
  source          text,
  metric_id       text                       -- the reproducible [m:metric_id]
);

create table ci.score_history (
  id           bigserial primary key,
  molecule_id  bigint not null references ci.molecule(id),
  snapshot     text,
  composite    integer,
  tier         text,
  changed_at   timestamptz not null default now(),
  change_reason text
);

-- record tier/composite movement (the "why did the rank move?" trail)
create or replace function ci.log_score_change() returns trigger as $$
begin
  if (tg_op = 'INSERT') or (old.composite is distinct from new.composite) or (old.tier is distinct from new.tier) then
    insert into ci.score_history (molecule_id, snapshot, composite, tier, change_reason)
    values (new.molecule_id, new.snapshot, new.composite, new.tier,
            case when tg_op='INSERT' then 'initial' else format('composite %s→%s, tier %s→%s', old.composite, new.composite, old.tier, new.tier) end);
  end if;
  return new;
end; $$ language plpgsql;

create trigger trg_score_change
  after insert or update on ci.target_score
  for each row execute function ci.log_score_change();

-- ── API read views (the backend / PostgREST surface) ────────────────────────
create view api.targets as
  select ts.id as target_id, ts.snapshot, ts.composite, ts.tier,
         ts.timing, ts.market, ts.competition, ts.propensity, ts.confidence,
         m.inn as molecule, m.brand, m.therapeutic_area,
         c.name as company, c.ticker, c.hq_country,
         le.months_to_loe, mk.value_usd_m as market_usd_m
  from ci.target_score ts
  join ci.molecule m on m.id = ts.molecule_id
  join ci.company c  on c.id = m.company_id
  left join lateral (select months_to_loe from ci.loe_event where molecule_id=m.id order by id limit 1) le on true
  left join lateral (select value_usd_m from ci.market where molecule_id=m.id and kind='revenue_at_risk' order by id limit 1) mk on true
  order by ts.composite desc;

create view api.scoring_details as
  select c.ticker, sf.domain, sf.raw_value, sf.points, sf.max_points,
         sf.confidence, sf.source, sf.metric_id
  from ci.score_factor sf
  join ci.target_score ts on ts.id = sf.target_score_id
  join ci.molecule m on m.id = ts.molecule_id
  join ci.company c on c.id = m.company_id;
