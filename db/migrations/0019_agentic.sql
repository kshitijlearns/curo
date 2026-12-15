-- Agentic Creator Studio (Cognizant Open Agentic Web Challenge).
-- An eight-agent network running in the browser (Neuro SAN runtime) works through one
-- project at a time. This schema is the source of truth the agents read and write through
-- site actions; only the creator's own approval (from the UI, never an agent tool) moves a
-- project through its gates:
--   PROFILE → DISCOVERY → OPPORTUNITY_SELECTED → IDEA_APPROVED → SCRIPT_APPROVED
--   → STORYBOARD_APPROVED → RECORDING → VALIDATION → READY
-- Every agent output is a versioned artifact with input_version_refs and source_refs; a
-- change upstream marks dependent artifacts stale instead of silently reusing them.

create table public.agentic_projects (
  id              uuid primary key default gen_random_uuid(),
  creator_id      uuid not null references public.creators (id) on delete cascade,
  title           text not null check (length(title) between 1 and 120),
  stage           text not null default 'PROFILE' check (stage in (
                    'PROFILE', 'DISCOVERY', 'OPPORTUNITY_SELECTED', 'IDEA_APPROVED',
                    'SCRIPT_APPROVED', 'STORYBOARD_APPROVED', 'RECORDING', 'VALIDATION', 'READY')),
  status          text not null default 'active'
                    check (status in ('active', 'blocked', 'cancelled', 'ready')),
  blocked_reason  text,
  revision_count  integer not null default 0,   -- agent-requested revisions (bounded)
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now()
);
create index agentic_projects_creator_idx on public.agentic_projects (creator_id, created_at desc);

-- Evidence the tools actually returned (web results, Instagram reels, hashtag pages).
-- Agents may cite only these ids, so a citation can't be invented.
create table public.agentic_sources (
  id           uuid primary key default gen_random_uuid(),
  project_id   uuid not null references public.agentic_projects (id) on delete cascade,
  kind         text not null check (kind in ('web', 'instagram_reel', 'instagram_profile', 'hashtag')),
  provider     text not null,                 -- tavily | apify | brightdata | mock (tests only)
  url          text,
  title        text,
  snippet      text,
  published_at timestamptz,                   -- when the source says it was published, if it does
  retrieved_at timestamptz not null default now(),
  query        text,
  data         jsonb not null default '{}'
);
create index agentic_sources_project_idx on public.agentic_sources (project_id, retrieved_at desc);

create table public.agentic_artifacts (
  id                  uuid primary key default gen_random_uuid(),
  project_id          uuid not null references public.agentic_projects (id) on delete cascade,
  kind                text not null check (kind in (
                        'creator_profile', 'trend_report', 'opportunity_set', 'idea', 'script',
                        'storyboard', 'take_review', 'validation_report')),
  version             integer not null,
  owner_agent         text not null,           -- A1 … A7
  status              text not null default 'draft'
                        check (status in ('draft', 'approved', 'rejected', 'stale', 'superseded')),
  payload             jsonb not null,
  input_version_refs  jsonb not null default '[]',   -- [{kind, artifact_id, version}]
  source_refs         jsonb not null default '[]',   -- [agentic_sources.id]
  approval            jsonb,                          -- {by, at, note, selection}
  stale_reason        text,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  unique (project_id, kind, version)
);
create index agentic_artifacts_project_idx on public.agentic_artifacts (project_id, kind, version desc);

-- Recording takes. Audio is kept privately (storage path), never in a public artifact.
create table public.agentic_takes (
  id                  uuid primary key default gen_random_uuid(),
  project_id          uuid not null references public.agentic_projects (id) on delete cascade,
  script_artifact_id  uuid not null references public.agentic_artifacts (id) on delete cascade,
  take_no             integer not null,
  status              text not null default 'analysed' check (status in ('analysed', 'stale', 'deleted')),
  consent             jsonb not null,           -- {analysis: true, transcription: bool, at}
  audio_path          text,
  duration_s          numeric(8, 2),
  measurements        jsonb not null default '{}',  -- acoustic (server) + visual (browser)
  transcript          text,
  created_at          timestamptz not null default now(),
  unique (project_id, take_no)
);

-- What happened, for the trace view and for judges: agent calls, approvals, revisions.
create table public.agentic_events (
  id          bigint generated always as identity primary key,
  project_id  uuid not null references public.agentic_projects (id) on delete cascade,
  actor       text not null,                  -- creator | A0 … A7 | system
  event       text not null,
  detail      jsonb not null default '{}',
  created_at  timestamptz not null default now()
);
create index agentic_events_project_idx on public.agentic_events (project_id, id);

-- ------------------------------------------------------------------ Row Level Security
create or replace function curo.my_agentic_project_ids() returns setof uuid
  language sql stable security definer set search_path = public
as $$
  select id from public.agentic_projects where creator_id = curo.current_creator_id()
$$;
revoke all on function curo.my_agentic_project_ids() from public;
grant execute on function curo.my_agentic_project_ids() to authenticated, service_role;

alter table public.agentic_projects enable row level security;
alter table public.agentic_sources enable row level security;
alter table public.agentic_artifacts enable row level security;
alter table public.agentic_takes enable row level security;
alter table public.agentic_events enable row level security;

grant select, insert, update on public.agentic_projects, public.agentic_sources,
  public.agentic_artifacts, public.agentic_takes to authenticated;
grant select, insert on public.agentic_events to authenticated;

create policy agentic_projects_own on public.agentic_projects for all to authenticated
  using (creator_id = curo.current_creator_id())
  with check (creator_id = curo.current_creator_id());
create policy agentic_sources_own on public.agentic_sources for all to authenticated
  using (project_id in (select curo.my_agentic_project_ids()))
  with check (project_id in (select curo.my_agentic_project_ids()));
create policy agentic_artifacts_own on public.agentic_artifacts for all to authenticated
  using (project_id in (select curo.my_agentic_project_ids()))
  with check (project_id in (select curo.my_agentic_project_ids()));
create policy agentic_takes_own on public.agentic_takes for all to authenticated
  using (project_id in (select curo.my_agentic_project_ids()))
  with check (project_id in (select curo.my_agentic_project_ids()));
create policy agentic_events_own on public.agentic_events for all to authenticated
  using (project_id in (select curo.my_agentic_project_ids()))
  with check (project_id in (select curo.my_agentic_project_ids()));
