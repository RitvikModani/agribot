-- AgriBot multicrop model: captures can carry any crop's label, and seasons can be chilli, cotton or groundnut.
-- Apply after 0006 and BEFORE deploying the API with the multicrop model: Supabase dashboard → SQL Editor → paste → Run.
-- Without it, a capture whose top answer isn't tomato is refused (the API answers 503 and the rover keeps retrying),
-- and the dashboard can't start a chilli, cotton or groundnut season.

-- Tomato keeps its short keys (old rows, and the rollback model). Every other crop is stored as "Crop___Disease",
-- so a new model needs no new migration as long as its labels keep that shape.
alter table public.captures drop constraint if exists captures_label_check;
alter table public.captures add constraint captures_label_check check (
  label in ('bacterial_spot', 'early_blight', 'healthy', 'late_blight', 'leaf_mold',
            'mosaic_virus', 'septoria_leaf_spot', 'spider_mites', 'target_spot', 'yellow_leaf_curl_virus')
  or (char_length(label) <= 80 and label ~ '^[A-Za-z(),_ -]+___[A-Za-z(),_ -]+$'));

alter table public.seasons drop constraint if exists seasons_crop_check;
alter table public.seasons add constraint seasons_crop_check check (crop in (
  'Apple', 'Blueberry', 'Cherry_(including_sour)', 'Corn_(maize)', 'Grape', 'Orange', 'Peach',
  'Pepper,_bell', 'Potato', 'Raspberry', 'Soybean', 'Squash', 'Strawberry', 'Tomato',
  'Chilli', 'Cotton', 'Groundnut'));
