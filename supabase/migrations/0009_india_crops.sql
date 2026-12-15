-- AgriBot all-India model: a season can now be any of the crops the model knows (rice, wheat, sugarcane, pulses,
-- vegetables, fruit trees, tea; model/multicrop/india_sets.py).
-- Apply after 0008 and BEFORE deploying the API from this change: Supabase dashboard → SQL Editor → paste → Run.
-- Without it, the dashboard can't start a season for the new crops. Captures need nothing new: 0007 already accepts
-- every "Crop___Disease" label. Safe to run more than once. Crops are only ever appended.
-- A crop on this list can be scanned, but its disease names stay "unsure" until it is on DISEASE_NAMING_CROPS
-- (docs/SAFETY.md).
alter table public.seasons drop constraint if exists seasons_crop_check;
alter table public.seasons add constraint seasons_crop_check check (crop in (
  'Apple', 'Blueberry', 'Cherry_(including_sour)', 'Corn_(maize)', 'Grape', 'Orange', 'Peach',
  'Pepper,_bell', 'Potato', 'Raspberry', 'Soybean', 'Squash', 'Strawberry', 'Tomato',
  'Chilli', 'Cotton', 'Groundnut',
  'Banana', 'Bean', 'Black_gram', 'Brinjal', 'Cabbage_cauliflower', 'Cassava', 'Citrus', 'Cucumber', 'Guava',
  'Mango', 'Papaya', 'Pigeon_pea', 'Rice', 'Snake_gourd', 'Sugarcane', 'Tea', 'Wheat'));
