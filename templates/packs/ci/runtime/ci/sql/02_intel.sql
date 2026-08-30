-- dk-customer-intelligence — intelligence-depth read model (feature 003, T002).
-- Additive to 01_schema.sql: successor lineage, defensibility risk, SWOT→service-fit,
-- epidemiology (reserved D005 slot), and the company cliff-exposure ranking.
-- Same discipline as 01: every fact carries source + confidence/label; the harness
-- materializes a pinned snapshot, the dashboard/BI read the api.* views.

-- ── successor lineage: a competitor that is the originator's own next-gen molecule ──
-- ci.competitor already exists (01_schema); tag its kind so successors are first-class.
alter table ci.competitor
  add column if not exists kind text not null default 'competitor'
    check (kind in ('successor', 'competitor', 'generic'));

-- ── defensibility risk: verdict + severity×probability, cited factors ───────────────
create table if not exists ci.risk_assessment (
  id            bigserial primary key,
  molecule_id   bigint not null references ci.molecule(id) on delete cascade,
  snapshot      text not null,
  verdict       text not null check (verdict in ('Defensible', 'At-risk', 'Likely-lost')),
  severity      text not null check (severity in ('H', 'M', 'L')),
  probability   text not null check (probability in ('H', 'M', 'L')),
  reasoning     text not null,
  assessed_at   timestamptz not null default now(),
  unique (molecule_id, snapshot)
);

create table if not exists ci.risk_factor (
  id            bigserial primary key,
  risk_id       bigint not null references ci.risk_assessment(id) on delete cascade,
  factor        text not null,
  value         text,
  source        text not null               -- 0 uncited risk factors
);

-- ── SWOT (4 quadrants, every bullet cited) → BL service fit ─────────────────────────
create table if not exists ci.swot_bullet (
  id            bigserial primary key,
  molecule_id   bigint not null references ci.molecule(id) on delete cascade,
  snapshot      text not null,
  quadrant      text not null check (quadrant in ('S', 'W', 'O', 'T')),
  point         text not null,
  source        text not null               -- 0 uncited SWOT bullets
);

create table if not exists ci.service_fit (
  id            bigserial primary key,
  molecule_id   bigint not null references ci.molecule(id) on delete cascade,
  snapshot      text not null,
  use_case      text not null,
  bl_service    text not null references ci.bl_service(name),
  status        text not null check (status in ('live', 'coming'))
);

-- ── epidemiology / addressable population (reserved slot, D005) ─────────────────────
-- Revenue-anchor is today's reliable market signal; epi enters as a cited 5th domain
-- when a curated/paid source is wired. value NULL + label GAP keeps the slot honest.
create table if not exists ci.epi_metric (
  id            bigserial primary key,
  molecule_id   bigint not null references ci.molecule(id) on delete cascade,
  indication    text,
  metric        text not null check (metric in
                  ('prevalence', 'incidence', 'addressable_population',
                   'dx_rate', 'tx_rate', 'net_cost_of_therapy')),
  value_num     numeric,                     -- NULL when label = GAP
  unit          text,
  geography     text not null,
  as_of_year    integer,
  source        text not null,
  label         text not null check (label in ('CONFIRMED', 'CONSENSUS', 'ESTIMATED', 'GAP'))
);

-- ── company cliff-exposure ranking (drug-first rollup → companies) ──────────────────
create table if not exists ci.company_ranking (
  id                   bigserial primary key,
  company_id           bigint not null references ci.company(id) on delete cascade,
  snapshot             text not null,
  rank                 integer not null,
  at_risk_molecules    integer not null check (at_risk_molecules >= 1),
  revenue_at_risk_musd numeric not null default 0,
  best_tier            text not null check (best_tier in ('A', 'B', 'C', 'D', 'E')),
  exposure             integer not null,     -- Σ composite across at-risk molecules
  soonest_loe_months   integer,
  ranked_at            timestamptz not null default now(),
  unique (company_id, snapshot)
);

-- ── API read views (extend the PostgREST surface) ──────────────────────────────────
create or replace view api.successor as
  select m.inn as molecule, c.ticker, comp.comp_molecule as successor,
         comp.sponsor, comp.phase, comp.moa, comp.trial_ids, comp.threat, comp.source
  from ci.competitor comp
  join ci.molecule m on m.id = comp.molecule_id
  join ci.company  c on c.id = m.company_id
  where comp.kind = 'successor';

create or replace view api.competitor as
  select m.inn as molecule, c.ticker, comp.comp_molecule, comp.kind,
         comp.sponsor, comp.phase, comp.moa, comp.trial_ids, comp.threat, comp.source
  from ci.competitor comp
  join ci.molecule m on m.id = comp.molecule_id
  join ci.company  c on c.id = m.company_id
  where comp.kind <> 'successor';

create or replace view api.risk as
  select c.ticker, m.inn as molecule, ra.verdict, ra.severity, ra.probability, ra.reasoning,
         rf.factor, rf.value, rf.source
  from ci.risk_assessment ra
  join ci.molecule m on m.id = ra.molecule_id
  join ci.company  c on c.id = m.company_id
  left join ci.risk_factor rf on rf.risk_id = ra.id;

create or replace view api.swot as
  select c.ticker, m.inn as molecule, sb.quadrant, sb.point, sb.source
  from ci.swot_bullet sb
  join ci.molecule m on m.id = sb.molecule_id
  join ci.company  c on c.id = m.company_id;

create or replace view api.companies as
  select c.ticker, c.name as company, c.hq_country, cr.rank, cr.at_risk_molecules,
         cr.revenue_at_risk_musd, cr.best_tier, cr.exposure, cr.soonest_loe_months
  from ci.company_ranking cr
  join ci.company c on c.id = cr.company_id
  order by cr.exposure desc;
