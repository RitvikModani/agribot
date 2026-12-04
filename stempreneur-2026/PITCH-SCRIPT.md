# AgriBot pitch script

STEMpreneur Grand Finale 2026 · 8 slides · 5 minutes, then 2 minutes of questions. Speakers: **Ritvik Modani** and **Kavish Agarwal**.

Each slide shows its time window and speaker, the lines to say, and answers to likely questions (not read out). The same text is in the deck's speaker notes.

## 1. Startup introduction
*0:00 → 0:30 · 30 s · Ritvik speaks*

- Good morning. We're Ritvik Modani and Kavish Agarwal from Skill Stork International School, mentored by Dr. Shruti Modani, and this is AgriBot.
- In the Zonal Round we built a rover that spots crop disease.
- Today we're showing you the business behind it.
- We help farmer groups catch disease early, with a rover that scans every plant and an app that tells farmers exactly what to spray.

**Questions and tips (don't read out):**

- Have the rover on the table, switched on, before you start.

## 2. Small farmers lose crops to disease they catch too late
*0:30 → 1:00 · 30 s · Kavish speaks*

- India loses 10 to 30 percent of its crops to pests and disease every year.
- In Warangal, a new pest wiped out a whole village's chilli in 2022.
- Our 50 field notes from Public Garden and New Shyampet confirm it: farmers need to catch disease early and get advice they can trust and afford.
- Our customers are farmer groups, called FPOs, and the small farmers in them.

**Questions and tips (don't read out):**

- Evidence: field visits to Public Garden and New Shyampet, 50 rover captures, NCRB, Agriculture Census and Warangal reports.
- If asked about the field visits: quote your field notes (how many people, who, and the top finding).
- We never say farmers don't know their fields: early spots are tiny and no one can check every plant every day.

## 3. AgriBot: a crop doctor that walks the field
*1:00 → 1:45 · 45 s · Ritvik speaks*

- This is our working prototype, and it does three things.
- First, it drives along the rows and photographs every plant, not just one leaf.
- Second, our own model and Google's Gemini diagnose the disease and say what to spray, in about ten seconds, and in our field checks Gemini was right about 90 percent of the time.
- Third, it keeps a record of every check.
- Unlike phone apps, which check one leaf at a time and need a smartphone, AgriBot covers the whole field, for about ten rupees per farmer a month.
- The farmer still decides; AI just gives him more eyes.

**Questions and tips (don't read out):**

- Point at the real rover while you speak. If there's time, tap Capture live.
- AI bias: our tomato model scored 78.5% on lab photos, so it's only a quick first check; Gemini makes the final diagnosis and was about 90% correct in our field checks. Below 60% confidence the app says 'Uncertain, retake' instead of giving advice.
- Be ready to say how the 90% was measured: how many plants, and what Gemini's answer was compared against.
- Is Gemini local? No. Our tomato model runs on our server for a free first check; Gemini runs on Google's servers.

## 4. 10,000 farmer groups, starting with Telangana
*1:45 → 2:15 · 30 s · Kavish speaks*

- India has 10,000 farmer groups under the national FPO scheme, with about 30 lakh farmers.
- At about 12,000 rupees per FPO a year, that's a market of about 12 crore rupees a year.
- We start in Telangana, with about 450 FPOs, and aim for 80 by year three.
- Our competitors are free apps that check one leaf, drones at 400 to 800 rupees an acre, and expert visits that take days.

**Questions and tips (don't read out):**

- The 450 is 142 central-scheme FPOs plus 311 cooperatives Telangana converted into FPOs. Call it an estimate.
- 80 FPOs is under a fifth of Telangana's FPOs, in three years.

## 5. Three ways we earn, from one customer: the FPO
*2:15 → 3:00 · 45 s · Ritvik speaks*

- We make money three ways.
- FPOs buy the AgriBot kit for 5,999 rupees, which costs us 3,000 to make.
- Then they pay 499 rupees a month for the app, about ten rupees per farmer.
- FPOs that can't pay upfront rent a rover for 999 rupees a month, repairs included.
- Either way, an FPO pays about 12,000 rupees in its first year.
- The FPO charges its farmers 30 rupees an acre per scan, so 34 scans a month cover the rent, while a drone costs 400 to 800 rupees an acre.

**Questions and tips (don't read out):**

- Model type: product sales plus subscription plus rental (pay-per-use).
- Why FPOs pay: one rover serves about 50 members, and the FPO earns from every scan after the 34th.

## 6. Profitable in Year 1, investment back in Year 2
*3:00 → 3:45 · 45 s · Ritvik speaks*

- To launch, we need 75,000 rupees: ten field-ready rovers, weatherproofing and spares, a year of cloud, and demo days.
- Each kit sells for 5,999 and costs 3,000, a fifty percent margin, and each app plan earns 354 rupees a month after cloud costs.
- With 10 FPOs in year one we make about 29,000 rupees profit, 1.3 lakh with 40 in year two, and about 3 lakh with 80 in year three.
- So the investment pays back in year two.
- These are estimates: founders are unpaid, and new FPOs pay for about half their first year.

**Questions and tips (don't read out):**

- Year 1: revenue ₹89,930 = 10 kits × ₹5,999 + about 6 months × 10 × ₹499. Costs ₹61,200 = 10 × ₹3,000 + cloud ₹16,200 + marketing ₹15,000.
- Year 2: revenue ₹3.3 L, costs ₹2.0 L (30 kits, cloud ₹5,800 a month, marketing ₹40,000).
- Year 3: revenue ₹6.0 L, costs ₹3.0 L (40 kits at ₹2,300, cloud ₹1.04 L, marketing ₹50,000, field support ₹50,000).
- Biggest cost risk is cloud: capped scans keep it at ₹145 per FPO against ₹499; even at 10x AI prices it stays under ₹499.

## 7. First 100 farmers, then the whole state
*3:45 → 4:30 · 45 s · Kavish speaks*

- Our first 100 customers are the 100 farmers in two pilot FPOs near Warangal, which we'll run free for three months and check against KVK experts.
- Then come demo days at Krishi Vigyan Kendras and WhatsApp videos in Telugu.
- In year two, agri-input dealers sell the kit for a commission, and an FPO that refers another gets a month free.
- Ritvik builds the product; I handle customers and partnerships.
- To scale, we'll move into Andhra Pradesh and Karnataka, add a long-range LoRa radio and an SMS remote for basic phones, and bring the rover's cost down to 1,500 rupees.

**Questions and tips (don't read out):**

- Risks: technical (AI errors) → two checks + KVK confirmation; financial (cloud cost) → scan cap; market (trust) → free pilot with results; operational (repairs) → rental includes repairs.
- We're minors: accounts are held by a parent, and we'll register the company through the school incubator before the first paid customer.

## 8. Every small farm, a crop doctor in its field
*4:30 → 5:00 · 30 s · Ritvik speaks*

- Our vision: every small farm in India with a crop doctor in its field.
- Fewer lost harvests, less wasted pesticide, and farmers who stay in control: AgriBot advises, the farmer decides.
- Our ask: 75,000 rupees to build ten field-ready rovers, and introductions to two farmer groups for our pilot.
- Catch it early. Save the harvest. Thank you.

**Questions and tips (don't read out):**

- Then invite questions and offer a live demo of the rover.
