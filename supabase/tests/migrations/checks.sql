-- Run by run.sh after every migration is applied. Each check raises on failure, so psql stops with an error.
-- These are the rows the API writes; if the database refuses one, a capture is lost and the rover keeps retrying.
begin;

create function pg_temp.refuses(sql text) returns boolean language plpgsql as $$
begin
  execute sql;
  return false;
exception when check_violation or not_null_violation then
  return true;
end $$;

insert into auth.users (id) values ('00000000-0000-0000-0000-00000000000a');
insert into public.devices (id, owner, name) values ('00000000-0000-0000-0000-0000000000d1', '00000000-0000-0000-0000-00000000000a', 'rover');
insert into public.fields (id, owner, name, length_m, width_m) values ('00000000-0000-0000-0000-0000000000f1', '00000000-0000-0000-0000-00000000000a', 'plot', 40, 20);

-- Every crop the multicrop model knows can have a season.
do $$
declare c text;
begin
  foreach c in array array['Tomato', 'Chilli', 'Cotton', 'Groundnut', 'Corn_(maize)', 'Potato', 'Rice', 'Wheat',
                           'Sugarcane', 'Pigeon_pea', 'Black_gram', 'Brinjal', 'Mango', 'Banana', 'Citrus', 'Tea'] loop
    insert into public.seasons (id, owner, field_id, crop, ended_at)
      values (gen_random_uuid(), '00000000-0000-0000-0000-00000000000a', '00000000-0000-0000-0000-0000000000f1', c, now());
  end loop;
end $$;
do $$ begin
  if not pg_temp.refuses($q$insert into public.seasons (id, owner, field_id, crop) values (gen_random_uuid(),
       '00000000-0000-0000-0000-00000000000a', '00000000-0000-0000-0000-0000000000f1', 'Coconut')$q$) then
    raise exception 'a season for a crop the model does not know was accepted';
  end if;
end $$;

-- Every label shape the model writes is stored, and junk is not.
do $$
declare l text;
begin
  foreach l in array array['early_blight', 'healthy', 'Chilli___leaf_curl', 'Cotton___bacterial_blight',
                           'Groundnut___early_leaf_spot', 'Corn_(maize)___Common_rust_', 'Pepper,_bell___healthy',
                           'Other___unknown_plant'] loop
    insert into public.captures (id, device_id, owner, label, confidence, verdict, leaf_fraction, top3, model_version)
      values (gen_random_uuid(), '00000000-0000-0000-0000-0000000000d1', '00000000-0000-0000-0000-00000000000a',
              l, 0.5, 'uncertain', 0.4, '[]', 'check');
  end loop;
end $$;
do $$ begin
  if not pg_temp.refuses($q$insert into public.captures (id, device_id, owner, label, confidence, verdict, leaf_fraction, top3, model_version)
       values (gen_random_uuid(), '00000000-0000-0000-0000-0000000000d1', '00000000-0000-0000-0000-00000000000a',
               'drop table captures', 0.5, 'uncertain', 0.4, '[]', 'check')$q$) then
    raise exception 'a label that is not crop___disease was accepted';
  end if;
end $$;

-- Every reason the field map can give for "unsure" is stored (api/app/fieldmap/unsure.py REASONS).
insert into public.seasons (id, owner, field_id, crop) values ('00000000-0000-0000-0000-0000000000a1',
  '00000000-0000-0000-0000-00000000000a', '00000000-0000-0000-0000-0000000000f1', 'Chilli');
insert into public.scan_sessions (id, owner, field_id, season_id, device_id, seq, started_at, speed_mps)
  values ('00000000-0000-0000-0000-0000000000b1', '00000000-0000-0000-0000-00000000000a', '00000000-0000-0000-0000-0000000000f1',
          '00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-0000000000d1', 0, now(), 0.5);
do $$
declare r text;
begin
  foreach r in array array['low_confidence', 'close_call', 'wrong_crop', 'blurry', 'dark', 'too_few_frames',
                           'split_votes', 'crop_not_validated'] loop
    insert into public.observations (owner, session_id, at, x, y, outcome, label, confidence, reason)
      values ('00000000-0000-0000-0000-00000000000a', '00000000-0000-0000-0000-0000000000b1', now(), 1, 1,
              'unsure', 'Chilli___leaf_curl', 0.7, r);
  end loop;
end $$;

rollback;
