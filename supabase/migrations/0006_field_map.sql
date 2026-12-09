-- AgriBot field map: fields, crop seasons, scan sessions, and what is kept of each frame (never the image).
-- Apply after 0005 and BEFORE deploying the API that uses it: Supabase dashboard → SQL Editor → paste → Run.
-- The API writes with the service-role key (bypasses RLS); the dashboard only reads its owner's rows.

-- Photos are used for the diagnosis, then dropped: new captures have no image.
alter table public.captures alter column image_path drop not null;

-- ───────────────────────────── tables ─────────────────────────────

create table public.fields (
  id             uuid primary key,
  owner          uuid not null references auth.users (id) on delete cascade,
  name           text not null check (char_length(name) between 1 and 40),
  length_m       real not null check (length_m > 0 and length_m <= 1000),   -- along the crop rows
  width_m        real not null check (width_m > 0 and width_m <= 1000),     -- across them
  cell_m         real not null default 2 check (cell_m > 0 and cell_m <= 1000),
  rotation_deg   real not null default 0 check (rotation_deg >= 0 and rotation_deg < 360),
  origin_lat     double precision check (origin_lat between -90 and 90),     -- the corner the first row starts at
  origin_lng     double precision check (origin_lng between -180 and 180),
  row_spacing_m  real not null default 1 check (row_spacing_m > 0 and row_spacing_m <= 20),
  created_at     timestamptz not null default now(),
  check ((origin_lat is null) = (origin_lng is null))
);
create index fields_owner_idx on public.fields (owner);

-- One crop on one field between two dates. Trends never mix seasons; an ended season is a read-only archive.
create table public.seasons (
  id          uuid primary key,
  owner       uuid not null references auth.users (id) on delete cascade,
  field_id    uuid not null references public.fields (id) on delete cascade,
  crop        text not null check (crop in (
                'Apple', 'Blueberry', 'Cherry_(including_sour)', 'Corn_(maize)', 'Grape', 'Orange', 'Peach',
                'Pepper,_bell', 'Potato', 'Raspberry', 'Soybean', 'Squash', 'Strawberry', 'Tomato')),
  started_at  timestamptz not null default now(),
  ended_at    timestamptz
);
create unique index seasons_one_active_per_field on public.seasons (field_id) where ended_at is null;
create index seasons_owner_idx on public.seasons (owner, started_at desc);

create table public.scan_sessions (
  id             uuid primary key,
  owner          uuid not null references auth.users (id) on delete cascade,
  field_id       uuid not null references public.fields (id) on delete cascade,
  season_id      uuid not null references public.seasons (id) on delete cascade,
  device_id      uuid references public.devices (id) on delete set null,
  seq            int not null check (seq >= 0),                 -- 0 = the season's first scan
  started_at     timestamptz not null,
  finished_at    timestamptz,
  speed_mps      real not null check (speed_mps > 0 and speed_mps <= 5),
  row_ends       jsonb not null default '[]',                  -- [{"t": unix seconds, "i": row end or null}]
  map_path       text,                                         -- {owner}/{field}/{season}/{session}.agbm.gz
  map_version    text,                                         -- hash of the file's bytes: the cache key
  map_bytes      int,
  cells_scanned  int,
  unsure_count   int
);
create unique index scan_sessions_one_open_per_device on public.scan_sessions (device_id) where finished_at is null;
create index scan_sessions_season_idx on public.scan_sessions (season_id, seq);

-- What survives of a frame. capture_id has no foreign key: the observation and the capture are written at once.
create table public.observations (
  id          bigint generated always as identity primary key,
  owner       uuid not null references auth.users (id) on delete cascade,
  session_id  uuid not null references public.scan_sessions (id) on delete cascade,
  capture_id  uuid unique,
  at          timestamptz not null,
  x           real not null,                                   -- field metres along the rows
  y           real not null,                                   -- and across them
  outcome     text not null check (outcome in ('healthy', 'diseased', 'unsure')),
  label       text,                                            -- PlantVillage label the model gave
  confidence  real not null check (confidence between 0 and 1),
  reason      text check (reason in ('low_confidence', 'close_call', 'wrong_crop', 'blurry', 'dark',
                                     'too_few_frames', 'split_votes'))
);
create index observations_session_idx on public.observations (session_id, at);

-- A person's answer to an unsure pin.
create table public.pin_resolutions (
  id           bigint generated always as identity primary key,
  owner        uuid not null references auth.users (id) on delete cascade,
  session_id   uuid not null references public.scan_sessions (id) on delete cascade,
  cell_row     smallint not null check (cell_row >= 0),
  cell_col     smallint not null check (cell_col >= 0),
  status       text not null check (status in ('healthy', 'diseased')),
  label        text,
  resolved_at  timestamptz not null default now(),
  check ((status = 'diseased') = (label is not null))
);
create index pin_resolutions_session_idx on public.pin_resolutions (session_id, resolved_at);

-- ───────────────────────────── row-level security ─────────────────────────────
-- Read your own; only the API writes.

alter table public.fields          enable row level security;
alter table public.seasons         enable row level security;
alter table public.scan_sessions   enable row level security;
alter table public.observations    enable row level security;
alter table public.pin_resolutions enable row level security;

revoke all on public.fields, public.seasons, public.scan_sessions, public.observations, public.pin_resolutions
  from anon;
revoke insert, update, delete on public.fields, public.seasons, public.scan_sessions, public.observations,
  public.pin_resolutions from authenticated;

create policy fields_select_own on public.fields for select to authenticated
  using (owner = (select auth.uid()));
create policy seasons_select_own on public.seasons for select to authenticated
  using (owner = (select auth.uid()));
create policy scan_sessions_select_own on public.scan_sessions for select to authenticated
  using (owner = (select auth.uid()));
create policy observations_select_own on public.observations for select to authenticated
  using (owner = (select auth.uid()));
create policy pin_resolutions_select_own on public.pin_resolutions for select to authenticated
  using (owner = (select auth.uid()));

-- ───────────────────────────── storage ─────────────────────────────
-- Private bucket of .agbm.gz map files (a few hundred bytes each); objects live under {owner}/.

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('fieldmaps', 'fieldmaps', false, 1048576, array['application/gzip'])
on conflict (id) do nothing;

create policy fieldmaps_objects_select_own on storage.objects for select to authenticated
  using (bucket_id = 'fieldmaps' and (storage.foldername(name))[1] = (select auth.uid())::text);

-- The dashboard hears a finished scan (new map_version) without polling.
alter publication supabase_realtime add table public.scan_sessions;
