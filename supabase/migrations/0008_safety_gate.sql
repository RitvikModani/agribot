-- AgriBot safety gate: the field map may now mark a spot "unsure" because the model's disease names are not yet
-- proven on that crop (reason crop_not_validated, docs/SAFETY.md).
-- Apply after 0007 and BEFORE deploying the API from this change: Supabase dashboard → SQL Editor → paste → Run.
-- Without it, every unsure frame on such a crop is refused by the database and the scan loses that spot.
-- Safe to run more than once. Reasons are only ever appended (api/app/fieldmap/unsure.py REASONS).
alter table public.observations drop constraint if exists observations_reason_check;
alter table public.observations add constraint observations_reason_check check (reason in (
  'low_confidence', 'close_call', 'wrong_crop', 'blurry', 'dark', 'too_few_frames', 'split_votes',
  'crop_not_validated'));
