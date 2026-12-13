# City Tutorial (Cities)

> **Type**: Tutorial | **Status**: ✅ Available | **Updated**: 2026-12-13 | [Document Index](../README.en.md)
> English | [中文](CITY_TUTORIAL.md)

> Give it a place name, and it builds a city that can run simulations.
>
> Panel: Console **Cities & population** tab ｜ Engine: `gaworld/city/` ｜ Backend: `gaworld/apps/city_api.py`
> CLI: `python -m gaworld.city create "绍兴柯桥"`

---

## Table of Contents

- [0. What It Is and When to Use It](#0-what-it-is-and-when-to-use-it)
- [1. Get Started in Five Minutes](#1-get-started-in-five-minutes)
- [2. The City-Building Pipeline](#2-the-city-building-pipeline)
- [3. Three Ways to Add Agents to a City](#3-three-ways-to-add-agents-to-a-city)
- [3.5 City Knowledge Base: Let Cities Influence Residents](#35-city-knowledge-base-letting-the-city-influence-residents)
- [3.6 Local Characteristics of Residents: locale.json](#36-resident-locale-characteristics-localejson)
- [3.7 The Place Itself: region.json](#37-the-place-itself-regionjson)
- [3.8 The Culture of the Place: culture.json](#38-the-culture-here-culturejson)
- [Country membership and governance](#country-membership-and-governance)
- [City and country libraries](#city-and-country-libraries)
- [4. Switching the Current City](#4-switching-the-current-city)
- [5. Directory Structure of a City Package](#5-city-package-directory-structure)
- [6. Panel Tour](#6-panel-guide)
- [7. CLI Quick Reference](#7-cli-quick-reference)
- [8. API Quick Reference](#8-api-quick-reference)
- [9. Design Trade-offs](#9-design-trade-offs)
- [10. FAQ](#10-frequently-asked-questions)

---

## 0. What It Is and When to Use It

Before this feature, GAWorld had only one city: `data/citymap.md` plus the `data/hangzhou_*` population, with a single global value. To change the location, you had to manually edit three paths in the configuration, with no way to switch back. `scripts/generate_citymap.py` can generate a map, but it **ignores the place name you provide** (drawing a random name from a fixed word pool), and it only overwrites that single file in place.

This feature turns “a city” into a **first-class citizen**:

| | Old `generate_citymap.py` | `gaworld.city` |
|---|---|---|
| Use real place names | ❌ Only reads the scale word in the description; the name is random | ✅ The place name becomes the city name |
| Real geography | ❌ | ✅ Nominatim geocoding + real OSM road network/POI/subway/rivers from Overpass |
| Multiple cities coexist | ❌ Overwrites the same file | ✅ `data/cities/<slug>/` are independent of each other |
| Includes environment | ❌ Map only | ✅ Climate based on latitude, social events based on scale, and automatic background prompt generation |
| Includes population | ❌ | ✅ Reuses `gaworld.population`, with residences placed in administrative districts that actually exist in the city |
| Switching | Manually edit config | `use <city>` with one command |

When to use which: If you only want to swap in a different map without caring where it corresponds to → the old script is sufficient. If you want the simulation to take place in a specific place, or need to maintain multiple cities simultaneously for comparison → use this.

---

## 1. Get Started in Five Minutes

```bash
# Go online: geocoding + fetch the real OSM road network, and generate 200 residents along the way
python -m gaworld.city create "绍兴柯桥" --size 200

# Let the simulation use this city
python -m gaworld.city use 绍兴柯桥

# Run as usual
python generative_city_sim.py run --sim-days 7
```

Without network access:

```bash
python -m gaworld.city create "柳溪村" --offline --scale tiny --size 100
```

`--offline` skips all network queries and procedurally generates the city entirely deterministically from the place name—the same place name always produces the same city, making it ideal for tests and reproducible experiments.

To create a city that does not exist, give it a description or a sketch:

```bash
python -m gaworld.city create "翡翠屿" \
    --description "热带火山岛上的小城，靠渔业和潜水旅游为生，北边是火山，港口在西南角"

python -m gaworld.city create "翡翠屿" --image ~/sketches/island.png
```

This is different from `--offline`: `--offline` merely avoids the network, while the city’s appearance is still determined by the hash of the place name; the volcano and fishing port in the description will not appear on the map. `--description` / `--image` use a different pipeline (see 2.5).

---

## 2. The City-Building Pipeline

Every layer can degrade because both “there is no network” and “this village is not on OSM” must still produce a city that can run:

```
地名
 ├─ 地理编码（Nominatim）───────失败──→ 合成地点记录（offline_place）
 ├─ 真实地图（Overpass / OSM）──失败──→ 只用程序化地图
 ├─ 程序化地图  ← 始终生成
 ├─ 地区档案（搜索 + LLM）──────失败──→ 空档案（退回纬度带 + 通用模板）
 ├─ 文化档案（按当地语言检索）─失败──→ 空档案（退回通用礼数与家庭结构）
 ├─ 环境配置
 └─ city.json 清单
```

A fictional city has no geocodable geography, so an alternative is used: what Nominatim and Overpass do for real places is handled here by a single large model call.

```
描述 / 草图
 ├─ imagine（LLM 出 JSON 设计）──失败──→ 报错，不静默退回程序化
 ├─ 渲染成同一份 citymap.md
 ├─ 气候与产业来自同一次调用
 └─ city.json 清单（place.source = imagined）
```

### 2.1 Geocoding Determines “How Big the Place Is”

The `addresstype` returned by Nominatim (`village` / `town` / `city` / `province`…) is mapped to five scale tiers; if it cannot be found, the system falls back to guessing from the `population` tag, and if that also fails, it uses `medium`. The scale also determines:

- The number of hubs in the procedural map and **whether there is a subway** (`tiny`/`small` do not)
- The wording of social events in the environment (a village has a “market day,” while only a large city has a “subway service disruption”)
- The upper limit of the bbox (see below)

`--scale` can override this determination.

### 2.2 The bbox Converges Based on Scale

The official bbox for an administrative district is often much larger than the “single city” you want. Keqiao District’s original bbox spans 66 km, and downloading it would pull in neighboring Zhuji’s Fengqiao and Dianskou towns, with residents commuting 70 km. The bbox is therefore narrowed by scale to `2 × SCALE_BBOX_HALF_DEG`; Keqiao District receives 28.9 km, capturing only places that genuinely belong to Keqiao, such as Lanting Subdistrict, Lizhu Town, and Fuquan Subdistrict.

### 2.3 Procedural maps are always generated

Even if the real map download succeeds, `citymap.md` will always be written. There are two reasons: it serves as a **fallback** (the city can still run after `map.geojson` is deleted), and it provides prompt context for the LLM.

Procedural map hub names retain their English structural names (`Central Block`, `Riverside Park`) because `infer_category` classifies nodes without declared categories using English keywords, and the submitted `data/citymap.md` follows the same convention. Only the city itself and the river use real place names.

### 2.4 Environment is derived from latitude and scale

Climate comes from `|lat|` (tropical / subtropical / temperate / continental / polar) and determines the natural-event pool—the same code produces “peripheral typhoon circulation” in Sanya and “blizzard warning” in Norilsk.

**There is an easily overlooked but crucial point here**: the `background` prompt is rewritten as well. The default background says “China · Hangzhou”; unless it is changed, agents in a new city would live in Keqiao while believing they were in Hangzhou.

Latitude is a coarse instrument: it cannot distinguish a coastal city from a mountainous city 300 km away, since both fall into the “subtropical” tier. When a city has a **regional profile** (see §3.7), the disasters and seasonal rhythms in the profile entirely replace the event pool for that latitude band—a mountainous city should not issue typhoon bulletins.

### 2.4.1 Network overhead during city generation

City generation asks the network nine questions (three about industries and six about the region), issuing them in parallel rather than waiting for them one by one. If all nine fail (no network), the two probes run first and abandon the search as a whole once they confirm that nothing can be found, rather than letting each query wait for the full timeout.

### 2.5 Fictional cities: description / sketch → city

`--description` or `--image` (the fictional city toggle at the top of the “New City” panel) lets the large language model do the work that Nominatim and Overpass normally perform for real places.

The model outputs JSON, not `citymap.md`. Asking it directly to write the instruction format produces failure modes such as “half the city was parsed, and nobody noticed”; with JSON, every field can be validated and has a fallback. The validation layer is deliberately permissive—the model may invent a nonexistent category, write coordinates outside 0–1, or forget to connect one district to the road network—the cost should be a simpler city, not a failed creation:

| Model flaw | Handling |
|---|---|
| Category is not in the vocabulary | Fall back to `mixed` |
| Coordinates are out of bounds | Clamp to 0–1 |
| Duplicate district name | Discard the latter one (otherwise the map layer merges them into a single node and takes the locations with it) |
| A district is not connected to the road network | Attach a collector road—unreachable districts mean that people who work there cannot get home |
| The subway has only two stations | Treat it as having no subway |
| Not a single urban district | Error. At this point, silently falling back to procedural generation will give you a city that ignores the description but looks as though it followed it |

The coordinate convention is hard-coded in the prompt: x=0 is the westernmost point, x=1 is the easternmost point; y=0 is the southernmost point, y=1 is the northernmost point. The map layer’s `+y` also uses north, so neither side needs to be flipped—if the description says “a volcano to the north,” the volcano will be at the top of the map.

Chinese place names must explicitly declare their categories. `infer_category` recognizes English keywords, so “fish market” and “community health station” would all be assigned to `mixed`, along with the wrong business hours and pedestrian-flow density. Therefore, each place also includes an additional `@node: 鱼市 | kind=place | category=commerce` line—with a category but no coordinates—while its position is still determined by the map layer’s block-layout algorithm.

Climate and industries come from the same call: “tropical volcanic island” in the description becomes `climate=tropical`, which is then converted into a representative latitude and passed to the environment layer, so the city really does experience typhoons; “depends on fishing and diving tourism for its livelihood” becomes an industry in `knowledge.json`, with `source` marked as `imagined` rather than `web`—so any downstream component can distinguish retrieved data from generated data. A fictional city will not search the web for industries: searching for a nonexistent place returns nothing at best, and a real place with the same name at worst.

> Two prerequisites. The sketch requires a multimodal model; if the routed model does not support image input, it will fail immediately,
> rather than pretending to have seen the image. Add `"vision": true` to the provider in the “Configuration” panel, or route `city_design`
> to a multimodal backend. In addition, the city-design output contains several thousand tokens, and this call will request its own
> `max_tokens=8000`，the provider’s default of 512 truncates the JSON midway.

---

## 3. Three ways to add agents to a city

All three are written as simulation-native readable `agents.csv` + `profiles.md`, with no conversion layer required.

### 3.1 Synthesizing residents in batches

```bash
python -m gaworld.city add-agents 绍兴柯桥 --size 200
```

Reuse `gaworld.population`’s full pipeline (IPF sampling, households, work units, social graphs), but replace `geography.district_weights` with the administrative districts that actually exist in this city, so a resident’s residence is written as “Lanting Subdistrict·Owner-occupied housing” instead of “Yuhang·Commercial housing.”

Residents’ names, occupations, and places of origin follow this city’s `locale.json` (see 3.6), so generating for a US city produces `Jessica Smith，本市户籍，居住于 Oak Ridge·独栋住宅`, while generating for Dongguan produces `陈家俊，外省户籍，居住于 新安·工厂宿舍`.

`--preset` may now be **omitted**: if omitted, the city’s researched population structure is used (Dongguan’s migrant population share is 0.62; US suburbs, 0.14). If provided, your values take precedence—explicitly selecting `aging_community` means you want an aging community, and it should not be overridden by the research results.

Appending is the default; `--replace` is what replaces. Note that an appended batch has its own households and social graphs and will not be woven together with the previous batch—to make the entire city interconnected, generate it all at once.

> `size` will be constrained by `normalize_spec` to 20–5000 (IPF needs a sufficient sample size to be stable).
> If you request 5 people, you will get 20. Both the CLI and the panel will explicitly report this rather than silently changing it.

The “social network situation” in a character profile describes that individual’s own position, not the household type. “Lives with spouse and children” appears only for the spouse in that household; a child is described as “lives with parents,” a child in a single-parent family as “lives with single parent,” and an elderly person as “lives with children and grandchildren.” The household type (nuclear family / three-generation household / shared housing) determines what the household looks like, not how every person in it lives—earlier versions applied the type directly to each member, so a fourteen-year-old student was described as “lives with spouse and children.”

Ready-made city packages for testing:

```bash
python scripts/audit_profiles.py            # All cities; exit code is 1 if there is a conflict
```

### 3.2 Appending a single agent

```bash
python -m gaworld.city add-agent 绍兴柯桥 --name 林素 --age 34 --job "社区医生"
```

If `--residence` is not provided, one is randomly selected from the city’s administrative districts.

### 3.3 Migrating an existing agent

```bash
python -m gaworld.city migrate 绍兴柯桥 --agent-id 31                # From the default corpus
python -m gaworld.city migrate 绍兴柯桥 --agent-id 5 --from-city 柳溪村  # From another city
```

State variables and character profiles are preserved, but the residence is reassigned; otherwise, the profile will continue to claim that the person lives in the original city. `--keep-residence` can disable residence reassignment.

> Residence rewriting uses the same regular expression as `parse_profile`, not literal replacement:
> Handwritten corpora say “Resides in Xihu District.” Generated corpora say “Resides in Yuhang·Commercial housing.”
> Literal replacement will match neither.

### 3.4 Residence is merely narrative; the actual location is calculated at runtime

Which node an agent lives at and where they work are selected from the map nodes by `gaworld/world/location.py`’s `assign_agent_locations` when the simulation starts. The `residence` column in the CSV only enters the character profile (“Resides in X”), so when changing cities, the only thing that actually needs to change is “the administrative district name it mentions.”

---

## 3.5 City knowledge base: letting the city influence residents

The map determines where residents are, while the knowledge base determines what kind of place this is—its industries, development priorities, and workforce needs. Without it, residents of Keqiao and Hegang live identically except for the name of their place.

### 3.5.1 Industry names are free-form text and are not bound to the six categories

`JOB_INDUSTRY_MAP` only has tech/finance/medical/education/service/trade, with no tourism. The knowledge base stores **the names actually used locally** (“textile industry,” “cross-border e-commerce,” “all-domain tourism”), and only when an industry must be passed to the economic module does `industry_mix()` map it to the nearest category.

This is intentional: a city’s character lives precisely in the distinctions erased by the six categories—collapsing tourism together with logistics and retail into `service` throws away the things we deliberately researched. Both the prompt channel and the skill channel use the real names.

### 3.5.2 Sources are divided into three layers, with greater conservatism at lower levels

```
联网搜索 + LLM 结构化 ──失败──▶ OSM 地图统计 ──太稀疏──▶ 空画像（什么都不声称）
```

**The LLM is explicitly prohibited from filling gaps with common sense**: the prompt says, “Do not supplement or speculate based on common sense; if it was not mentioned in the search results, do not write it.” For a real city, a confident statement such as “Keqiao is primarily driven by tourism” would be treated as fact by all four downstream channels, which is far worse than an empty profile.

The map fallback also has thresholds. The number of OSM nodes measures annotation density, not employment. The Shaoxing map package contains only 55 residential areas + 22 schools; calculating proportions directly would yield “education industry 100%”—disguising annotation density as an economic conclusion. Therefore, at least 2 distinct industry categories and 6 nodes are required. If these thresholds are not met, an empty profile is returned, all four channels remain silent, and the simulation reverts to its behavior without this feature.

### 3.5.3 Four influence channels

| Channel | Point of Effect | Effect |
|---|---|---|
| **Prompt** | `background` → cognition/schedule/goals | Residents know what kind of city they live in |
| **Skill growth** | `derive_growth_profile` + `evolve_growth_profile` | Residents of tourism cities are more likely to become tour guides or study hotel management |
| **Employment income** | `economy.macro.industry_conditions` | Income coefficients are higher in locally dominant, growing industries |
| **City-level RAG** | Each resident’s `external_info` | City facts can be retrieved and ranked alongside personal external information |

**There is one essential detail about the skill pathway**: `profile_signature` is the cache key for the growth profile. After adding city influence, the city signature must be folded into this key; otherwise, the same resident would share a cache between the textile city and the tourism city, and the second city’s influence would never appear.

**The employment pathway does not change a single line of code in the economic module**: `industry_conditions` was already read from configuration; the city package merely provides a configuration override.

**Career motivation and social contagion are two separate pathways**: learning to be a tour guide because the government promotes tourism is a career decision (`kind=skill`, `category=职业`, `career_link=True`), not a hobby picked up from friends. The default adoption probability is half that of social contagion (`adopt_chance × opportunity_factor`)—the city economy pushes people forward month by month; they do not switch jobs overnight.

### 3.5.4 Runtime news: two clocks

A 365-day simulation may finish in a single afternoon. “Pull today’s news once per simulation day” amounts to issuing 365 searches within the same real-world afternoon, even though the news has not changed. Therefore:

- Fetching is gated by **real time** (`city_news.ttl_hours`, default: 6 hours)—no matter how fast the simulation runs, it fetches only once
- Feeding rotates by simulation time—each simulation day takes a different small slice from the cache, so long runs do not feature the same headline every day

Measured result: 365 simulation days within the same TTL window = **2 searches** (one for each of the two queries). Even if the network goes down, it will not retry every simulation day—the timestamp still updates and the window still advances.

```bash
python -m gaworld.city knowledge 绍兴柯桥               # View
python -m gaworld.city knowledge 绍兴柯桥 --rebuild     # Online reconstruction
python -m gaworld.city knowledge 绍兴柯桥 --rebuild --offline  # Estimate using maps only
python -m gaworld.city news 绍兴柯桥 --refresh          # Fetch only when expired
python -m gaworld.city news 绍兴柯桥 --force            # Force fetch
```

Below “City Map” on the panel are three buttons corresponding to these same three actions.

---

## 3.6 Resident locale characteristics: `locale.json`

The knowledge base answers “What is this place used for?”, while locale answers “What are the people who live here called?”

Before this, the population synthesizer hardcoded a Chinese setup: nationwide common surnames and four household-registration categories—local/within-province/other-province/foreign—plus residential forms such as commodity housing and old residential compounds. Thus, a U.S. city built with the `us_suburb` template is statistically American, but its people are Chinese—“Wang Wei, 28, local household registration, lives in Xigushan · commodity housing”.

An additional LLM research pass is performed when a city is created, producing `locale.json`:

| Field | Purpose | Mainland China | U.S. suburbs |
|---|---|---|---|
| `surnames` / `given_*` | Name pool | Wang / Li / Zhang / Liu / Chen…… | Smith / Johnson…… |
| `given_mode` | How names are spelled | `compose` (surname + 1~2 characters) | `whole` (full given name) |
| `residency` | Four household-registration categories | Local / within province / other province / foreign | Local city / local state / other state / foreign |
| `residence_suffixes` | Residential form | Commodity housing / old residential compound / shared housing | Detached house / townhouse / rental apartment |
| `suggested_overrides` | Population structure recommendation |，| Median age 39, non-local share 0.14 |

Surnames are looked up by city, not by country. Guangdong should be dominated by Chen, Huang, Liang, Lin, and Luo rather than copying the nationwide Hundred Family Surnames; in a manufacturing city such as Dongguan, the non-local population share should reach at least 0.6.

```bash
python -m gaworld.city locale 东莞长安              # Let’s see what this city is currently using
python -m gaworld.city locale 东莞长安 --rebuild    # Conduct another survey (for cities that existed before the city was founded, fill this in)
```

### 3.6.1 Localize names only, not profiles

Character biographies and job titles remain Chinese by design:

- The `parse_profile` of `gaworld/sim/agents_loader.py` uses a regex of the form `**基础信息**：…NN岁，…户籍，居住…` to read archives;
- `gaworld/economy/finance.py` infers industry and income range from **Chinese keywords** (operations / sales / engineer).

Changing job titles to English immediately breaks both contracts, and it breaks them silently—all industries fall into the fallback classification. Therefore, even in a U.S. city, `residency` still uses Chinese terms (本市/本州/外州); only their semantics are correct.

### 3.6.2 Fall back to mainland defaults if research fails, and say so

locale research, like the knowledge base, is best-effort and never blocks city creation. Failure, offline city creation, and fictional cities all fall back to the inland default pool—the behavior that existed before this feature—and a `locale.default` is recorded in `city.json`’s history. Therefore, if an American city is full of `王伟`, there is a reason you can look up; it is not mysticism.

## 3.7 The place itself: `region.json`

The knowledge base answers “What is this place for?”, locale answers “What are the people who live here called?”, and the regional profile answers “What does this place look like, and how do locals live?”

Without it, the city has only the “latitude band + scale” layer: Hangzhou and Lin’an are both subtropical and are both written as “persistent plum rains and humid air”; Lin’an’s actual character is mountainous and hilly terrain, the Tiaoxi River running through the city, and concentrated plum rains from March through June. These differences are visible only in weather events and residents’ daily lives.

One additional research pass is performed during city creation (six searches + one model call), producing `region.json`:

| Field | What it governs | Where it is applied |
|---|---|---|
| `terrain` / `water` | Terrain and waterways | Background prompt, event-generation context |
| `climate` / `hazards` / `seasons` | Climate, hazards, seasonal rhythms | **Replaces** the latitude-band event pool |
| `culture` / `dialect` | Local customs and dialect | Background prompt, the values line in resident profiles |
| `diet` / `commuting` | Food and transportation | The daily life line in resident profiles |
| `livelihood` | What locals do for a living | Background prompt, resident RAG |
| `festivals` / `landmarks` / `services` | Festivals, landmarks, public services | Background prompt, event-generation context |
| `habits` | Everyday resident details (short phrases) | Written into each resident profile individually |
| `suggested_overrides` | Recommended population structure | Population-sampling parameters (only when `--preset` is unspecified) |

Three applications:

1. **Environment**: The profile’s hazards and rhythms replace the latitude-band event pool as a whole; terrain and waterways are included in the event-generation context—flash floods and waterlogging are not the same thing.
2. **City background**: The profile paragraph is appended after `background`, while `background` is the line visible in every cognition step.
3. **Residents**: The profile’s habits, food, and transportation are written into the “daily life and living habits” line of each resident profile and assigned deterministically by id—the same city generates the same residents every time. Recommended population structure (age distribution, nonlocal share, income) also comes from here.

```bash
python -m gaworld.city region 杭州临安            # Let’s see what this city is using now
python -m gaworld.city region 杭州临安 --rebuild  # Conduct a new investigation and refresh the event pool in sync
```

### 3.7.1 No Evidence, No Entry

Profiles contain only what the research found: fields not mentioned in the search results are left blank, and the model is not allowed to fill them in from general knowledge. If nothing can be found, the entire profile is left blank, the behavior falls back to “latitude band + generic template,” and a `region.empty` is recorded in history.

This is not conservatism; it is because every downstream component treats these fields as facts: a fabricated “local acid rain rate of 100%” would become a daily weather broadcast event and would also be written into every resident’s retrieval memory.

### 3.7.2 Local Industry Determines Residents’ Occupations, but Does Not Eliminate Other Industries

Industries found in the city profile are converted into the economic module’s six categories and mixed into the industry distribution used for population sampling: residents of a tourist city are more likely to work in services; the local mix takes 65% of the weight, with the remaining 35% left to the general distribution—otherwise, a town where only two industries were found would have no school and no doctor. Only profiles produced through online research count: profiles estimated from maps would fold every unrecognized category into `servie`, which amounts to fabricating an entire industry distribution from a rough mapping.

## 3.8 The culture here: `culture.json`

The knowledge base says “What does this place do?”, locale says “What are the people living here called?”, the regional profile says “What does this place look like?”, and the cultural profile covers the remaining question: How do people here interact?

It is structured because these are not background facts but constraints:

| Field | What it governs | Where it is applied |
|---|---|---|
| `family_structure` | Co-residence structure and intergenerational relationships | **Household structure sampling** (three generations under one roof vs. nuclear family), background prompt |
| `religion` | Beliefs and religious life | Background prompt |
| `etiquette` | Greeting customs, forms of address, visits, and taboos | The values line in resident profiles |
| `work_culture` | Attitudes toward working hours, workplace hierarchy, and overtime culture | The daily life line in resident profiles (for employed residents only) |
| `public_norms` | Queuing, public spaces, waste sorting | Background prompt |
| `gender_generation` / `time_money` | Gender and generational expectations, attitudes toward time and money | The values line in resident profiles |
| `ethnicity` | Ethnicity／immigrant composition and language | Background prompt |
| `rituals` | Daily rituals (short phrases that can go directly into the profile) | Write into each resident's profile one by one |
| `holidays` | Festivals and holidays (broadcastable events) | **Enter the event pool** |
| `identity` | Local identity (overseas Chinese hometown, old industrial city, immigrant city) | Background prompt, one sentence on values |
| `suggested_overrides` | Household structure recommendations | Average household size, proportion living alone / living with three generations / sharing housing |

### 3.8.1 The search language follows the country

This is the detail at this layer that is easiest to get wrong—and potentially the most consequential.

The original search templates hard-coded Chinese, so searches for “Tokyo” returned the Tokyo described by Chinese travel bloggers, while “Berlin” meant the Berlin from Chinese travel guides—both were secondhand accounts, and what was lost was the everyday life of actual locals. Therefore, research should **select the search language by country**: Chinese for China, Japanese for Japan, German for Germany, French for France, and so on. If a language is unavailable for a country, fall back to English (the broadest-coverage secondary language).

The output remains in Chinese (the simulation’s internal language), but **proper nouns retain their original form and are accompanied by Chinese glosses**: Gion Matsuri (祇园祭), Holi (洒红节).

### 3.8.2 Different regions of China must be treated separately

For Chinese cities at the same profile layer, regions must be distinguished: clan ties and overseas-Chinese hometowns in South China; work-unit compounds in North China; clan villages in Southwest China; New Year customs and banquet culture in Northeast China; maritime livelihoods along the coast; and aridity and bazaars in Northwest China. The prompt explicitly states: “Do not impose the image of China on foreign cities, and vice versa.”

### 3.8.3 Three implementation points

1. **Household structure**: Household structure recommendations change the average household size and the proportions of three-generation households, people living alone, and shared housing—this is where cultural realities take precedence over demographic statistics.
2. **Resident profiles**: Etiquette and local identity go into “Values and Attitudes toward Public Affairs,” while daily rituals and workplace rules go into “Daily Life and Living Habits.” Workplace rules apply only to employed people, not to students or retirees.
3. **Background and events**: The cultural section follows `background` (visible at every cognition step), while local festivals enter the event pool—the city celebrates its own festivals rather than observing “school holidays.”

```bash
python -m gaworld.city culture 杭州临安            # See what this city is currently using
python -m gaworld.city culture 杭州临安 --rebuild  # Conduct fresh research and synchronously refresh the event pool
```

---

## Country membership and governance

Open **Cities & population → Countries and governance** and select a country to see its cities and combined seed population. Personal copies of a city do not add to that population. Existing cities are grouped by the two-letter code in their geographic data. Cities without a code appear under **Unassigned**.

1. Open **Create country** and enter a name. A real country can use a two-letter code. A fictional country can leave it blank.
2. Under **Change city affiliation**, choose a city and a country, then save. Choose **Use geographic affiliation** to remove a manual assignment.
3. Select the target country and publish a daily minimum for basic income, unemployment benefit or pensions. Withdraw a standard to return future runs to the local rate. In shared deployments, administrators manage countries and members can view them.
4. Start separate simulations with the economy enabled in two member cities. Refresh the country page to see the version applied in each city, simulation day, days covered, amount paid and recipient counts per program. A selected personal world shows only its own records. Distributed records identify the executing node.

A run fixes its standards at launch. Publishing a standard activates municipal public-sector settlement. Local government changes and decrees remain subject to the floor. For example, with a national daily minimum of 35 yuan for basic income, a city that already offers 50 yuan still pays 50. The city treasury covers payments under the existing eligibility and registration rules. Each reported amount includes any higher local payment. A record indicates if economic settlement was disabled.

Country definitions and standards live in `data/countries.sqlite`. Manual affiliations travel with the city in `country-membership.json`. The default world's affiliation lives in `data/country-membership.json`. Copy the registry and memberships together to move an installation. The endpoints are `GET /api/countries`, `POST /api/countries`, `POST /api/countries/assign` and `POST /api/countries/policy`.

## City and country libraries

Select a city under **Cities** and open **City library**, or select a country under **Countries and governance** and open **Country library**. A city lists both local references and those of its country. For example, keep a ferry timetable in its port city's library and a national transit pass guide in the country library so every member city can retrieve it.

1. Under **Add a reference**, enter a title and text or choose **Upload a document**. You can supply a source. TXT, Markdown, DOCX and text-based PDF files are supported up to 5 MiB and 80,000 extracted characters each. Run OCR on scanned documents first.
2. Search by title, source or body text to see matching passages. Select a title to read the full text or download the uploaded original.
3. Open a reference in its owning library and select **Delete reference**. Each city links to its country's library. On shared installations, administrators can edit either level. Members with city creation rights can edit cities they created.

During simulation, fast-forward runs and interviews, residents retrieve passages relevant to their activity, occupation, goals or the question. Each retrieval can include up to two city references and two country references, with titles and sources. Subsequent local searches reflect additions and deletions. Generated answers retain their original text. Distributed nodes use the references in their downloaded world package. Portable batch experiments use the references frozen when the batch was created.

## 4. Switching the current city

There are three entry points, all using the same toggle (`"city"` under `dashboard_config.json`):

```bash
python -m gaworld.city use 绍兴柯桥      # CLI
python -m gaworld.city use --clear 绍兴柯桥   # Restore default world
```

- **Console “City” tab** → Select a city, then click “Run with this city”
- **“City” dropdown on the console’s main panel** (the first run control) → Select a city directly, then click “Run simulation”

Each dropdown item displays `城市名 · N 人 · 真实地图/程序化`. Cities without residents cannot be selected—they cannot run, so rather than having the server reject your selection afterward, they are unavailable from the start.

### Agent IDs are numbered separately for each city

This is the easiest trap to fall into: numbering starts at 1 in every city. If the configuration retains `agent_ids: [37]` and you then switch to a city with only 30 residents, `build_agent` will apply `.iloc[0]` to an empty result, and minutes later a bare pandas `IndexError` will be raised in the run log—by which time you will no longer be watching.

Therefore, it is **intercepted before the run**:

```
城市「梅湾村」只有 30 位居民，但 Agent IDs 里有 [37]。请改成 1–30 之间的编号。
```

The Agent IDs input box beside the dropdown also changes its placeholder to the current city’s actual range (`1-30`).

After a city is selected, these configuration items collectively point to that city package:

| Configuration item | Source |
|---|---|
| `map_mode` / `map_path` / `real_map_path` | City package (it is `real` only if there is `map.geojson`) |
| `csv_path` / `md_path` | City package (written only if it has a population) |
| `environment` / `external_environment` | `environment.json` |
| `background` | `environment.json` |
| `memory_dir` / `log_dir` / 13 additional runtime directories | The city’s **runtime root directory** (see below) |

**Precedence**: `dashboard_config.json` → global `data/environment_config.json` → **city package** → `GAWORLD_CONFIG_OVERRIDES`.

The city being placed after the global environment file is deliberate: that file is a default, not an intention targeted at a particular city. Otherwise, a city with a continental climate would inherit subtropical events from the global file. Yet `GAWORLD_CONFIG_OVERRIDES` still takes effect last, preserving the escape hatch.

> A deleted city remaining in the configuration will not prevent the simulation from starting—if parsing fails, it falls back to the default world.

### Each city has its own runtime root directory

After a city is selected, the entire runtime tree moves from `output/` to `output/cities/<slug>/`:

```
output/cities/<slug>/
├── memory/          记忆、sim_state.json（世界时钟）、向量库、目标、关系、经济状态
├── logs/            每个 agent 的运行日志
├── diaries/         日记
├── state/           状态曲线 CSV      ├── economy/       经济账本
├── visualization/   轨迹 trace        ├── network/       社交网络图
├── environment/     环境事件时间线    ├── life_events/   生活事件
├── intervention/ ├── work/ ├── collaboration/ ├── twin/ ├── imported_agents/
```

This is necessary, not merely organizational: memories and logs are named only by agent id, and `sim_state.json` contains only one world clock. Sharing one tree means that resident 1 in City A and resident 1 in City B use the same `agent_1.json` and the same calendar—switching cities does not create a new world; it allows new residents to inherit the lives of the previous city’s residents.

A few things to know:

- **When no city is selected, everything remains unchanged**: still `output/memory` and `output/logs`. Existing data is not altered.
- The directory names are aligned item by item with the default `output/` tree: Analytics reads them by appending `state/` and `economy/` to the runtime root directory, while the replay page uses glob `output/*/visualization` to find traces.
- The runtime root is placed in `output/` rather than inside the city package because the city package is the *definition* of the city. It should be directly copyable to others without carrying along twenty years of someone’s memories.
- Deleting a city also deletes its runtime directory. Otherwise, recreating a city with the same name would cause the new residents to directly inherit the deleted city’s memories and world clock.
- The mapping table is at `RUN_PATHS` in `gaworld/city/config.py`.

> Related: an agent that has never run starts counting from the game’s start date rather than continuing from another agent’s day count
> (`agent_last_day` recorded per agent in `sim_state.json`).

---

### 4.1 Travel on real streets

In the simulation console, select **Real routes** under run options, or run `python generative_city_sim.py run --real-routes`. The default Hangzhou map includes its offline street network. This option requires tick-level simulation because fast-forward skips individual journeys.

Residents walk, cycle or drive along streets permitted for their mode and direction. The simulation approximates access from each place with a straight connector to a reachable street within 250 metres and uses the full distance, including both access legs, to estimate trip duration. A resident who would normally take a bus or metro drives if they own a car and takes a taxi otherwise. A resident with no available route stays at the origin and the trace records `unreachable`. The model covers street access and direction. Turn restrictions, transit services and live traffic are outside its scope. Enabling simulated congestion applies the modelled street loads to later journeys.

Play or scrub the run in the results workbench to see residents move along the recorded bends. Routing and replay use local data throughout.

For another real city, obtain a regional OpenStreetMap extract covering the city. Install `osmium` in the preparation environment and run the command below. Include the resulting `map.streets.json.gz` alongside `map.geojson` when copying the city.

```bash
python -m pip install osmium
python -m gaworld.city.prepare_streets data/cities/绍兴/map.geojson /path/to/zhejiang.osm.pbf
```

The included Hangzhou streets come from Geofabrik’s `zhejiang-261202.osm.pbf`, cropped to the map’s places with a 0.02-degree margin. Data © OpenStreetMap contributors, ODbL 1.0. [Regional extracts](https://download.geofabrik.de/asia/china/zhejiang.html) · [Licence](https://www.openstreetmap.org/copyright)

## 5. City package directory structure

```
data/cities/<slug>/
├── city.json                 清单：地名、坐标、bbox、规模、地图模式、人口数、操作history
├── citymap.md                程序化地图（始终存在：兜底 + 提示词上下文）
├── map.geojson               真实 OSM 地图（抓取成功才有）
├── environment.json          环境事件 + background
├── knowledge.json            城市画像（产业、发展重点、紧缺岗位、来源链接）
├── locale.json               居民的姓名池、居住形态、户籍分档、人口结构建议
├── region.json               地区档案：地形、气候灾害、民风方言、饮食出行、日常习惯
├── culture.json              文化档案：家庭结构、信仰礼数、职场规矩、公共规矩、节日与认同
├── news.json                 本地新闻缓存（按真实时间刷新）
├── agents.csv                人口状态（utf-8-sig，仿真器契约）
├── profiles.md               人物小传
└── population_manifest.json  人口生成的可复现记录
```

The registry is a directory scan, not an index file—indexes can silently diverge from reality when someone manually copies or deletes folders. Directories with a corrupted manifest are skipped without making the entire registry unavailable.

### Projection anchors in `city.json`

The `meta.origin` of a real map package records the city’s own projection anchor:

```json
{"lat": 30.084796, "lng": 120.490807, "lat_per_km": 0.009009009, "lng_per_km": 0.010381686}
```

The map layer’s built-in constants are calibrated for Hangzhou (approximately 30°N), at about 96 km per degree of longitude. At another latitude, longitude degrees shrink according to `cos(lat)`—using the Hangzhou constants to calculate east–west distance in Paris (48.86°N) yields a result that is 31% too large. With an anchor, the error drops to zero. Packages without `meta.origin` (such as the committed `data/hangzhou_real.geojson`) behave exactly as before.

---

## 6. Panel guide

**City management** (`/console#city`) lets you search by name, region or city ID and sort by population. The “In use” marker indicates which city the next simulation will use. Browsing a city or choosing an import destination leaves this setting unchanged.

Choose **New city** to use a real place or design a fictional one. Enter 0 for the initial population to start with an empty city. In the city details you can generate residents using the city profile, add one person or migrate a resident. Bulk generation appends by default. Replacing the population overwrites existing resident profiles.

**Population** (`/console#city?tab=population`) also opens from the old `/console#population` link.

1. Choose **Design population** in a city's details to select that destination. You can also open Population directly and leave the destination blank.
2. Choose a template, population size and random seed. Adjust household, age and employment settings in step 2. Generate and review the roster. Regenerate after changing the inputs.
3. Simulate groups, validate results or export files independently. These actions leave city rosters unchanged. The default dataset cannot receive a sample.
4. Under **Add to a city**, check the destination and counts, then confirm. Residents retain their names, ages, jobs and initial states. IDs continue from the city's highest ID, and each household receives a local address. The same sample can only be added once to a given roster. Existing personal world copies stay unchanged.

**City map** supports wheel zoom, dragging to pan and double-clicking to reset. It uses the same renderer as the console map panel and simulation replay (`site/dashboard/citymap-view.js`), so the map shown here is exactly the same as the one used when running. A row below lists the map source, number of locations, number of roads, rivers, and subway.

The preview always shows the actual map the city will use—a real map when a real OSM package is available and a procedural map otherwise—so there is never a case of “previewing one map and running another.” The map is cached on the server using `(路径, mtime)`, and regenerating a city automatically invalidates the cache.

Below the map are three cards: **City Knowledge Base** (what this city does), **Regional Profile** (the place itself: terrain, climate hazards, local customs and dialect, food and transportation, and residents’ daily habits), and **Cultural Profile** (how people here interact: family structure, etiquette, workplace rules, festivals, and identity). All three have a “Rebuild Online” button: rebuilding the Knowledge Base only changes the profile; rebuilding the Regional Profile also refreshes the city’s weather event pool—the disasters and rhythms in the profile entirely replace those for the latitude band. Rebuilding the Cultural Profile refreshes the portion of the event pool into which local festivals are added.

**City residents** includes paginated search results. The city’s population is read directly from the city package, so it can be viewed without first switching to the current city. Search by name / occupation / residence / ID, with each row’s “View in Workbench” link carrying `?city=<slug>&agent=<id>` into Agent Studio—IDs must travel with the city; see [Agent IDs are numbered separately for each city](#agent-ids-are-numbered-separately-for-each-city).

### Switching cities in Agent Studio

The “Select City” control in the upper-left corner of the workbench means “Set as Current City”: whichever city is selected becomes the current city (equivalent to `POST /api/city/select` or CLI `python -m gaworld.city use <city>`), and editing mode is entered immediately without restarting the panel service—the server re-resolves `csv_path` / `md_path` / the Big Five personality table from the current configuration on every request.

The workbench always edits only the current city, because:

- IDs start at 1 independently in each city;
- Memories, social and financial data (`output/cities/<slug>/memory/`), and Big Five personalities (`agents_big5.csv` in the city package) are stored by ID and follow the current city;
- Editing two cities simultaneously would write changes made to resident 3 in City A under resident 3 in City B.

When entering from the city panel via “View in Workbench” (`?city=<slug>&agent=<id>`), it is only read-only browsing and will not change the current city; clicking the “Set as current city” button on the panel switches to that city and enters edit mode. Newly initiated simulations will also use this city.

Online creation takes 20–60 seconds (depending on the Overpass mirror’s status); the form is disabled and displays progress text during the process.

---

### Send knowledge to residents

Open **Agent Studio → Knowledge channel**. Search for keywords and select the excerpts to deliver, enter a web link to read the full page, or upload a TXT, Markdown, text-based PDF or DOCX file. Send up to 100 sources per delivery. Searches request up to 20 results by default. The provider may return fewer. Run successive searches, select multiple files or enter one link per line to append previews to the same list. Identical sources appear once. Each file may be up to 5 MiB and each source may contain up to 80,000 characters of extracted text.

Preview the text and source. Select individual residents across populations, one entire city or world, or all residents you manage. Check the count for each population before sending. People who join later need a separate delivery. The receipt shows how many residents have the material and how many received new material. If some destinations fail, retrying skips identical material already delivered.

Delivery history lists sends and retries starting with the most recent. Expand a receipt to see its sources, recipients in each population, newly reached residents and any failures. Receipts survive reloads and server restarts. Earlier material lists the retained recipient IDs by source and population.

Each population stores its own `knowledge.sqlite` in its memory directory. Resetting memory clears these deliveries. Normal simulation steps, fast-forward periods and interviews retrieve a sourced passage. Interviews use the question as the query. When no terms match, residents see the opening passage from the most recent delivery. The receipt confirms the material is available for recall. Residents choose how to use it in context.

## 7. CLI Quick Reference

```bash
python -m gaworld.city create <地名> [--slug S] [--scale tiny|small|medium|large|metro]
                                     [--offline] [--force] [--seed N]
                                     [--size N] [--preset P]
                                     [--description "…"] [--image 草图.png]
python -m gaworld.city list [--json]
python -m gaworld.city show <city>
python -m gaworld.city add-agents <city> --size N [--preset P] [--seed N] [--replace]
python -m gaworld.city add-agent  <city> --name N --age A [--gender] [--job]
                                         [--hukou] [--education] [--income] [--residence]
python -m gaworld.city migrate <city> --agent-id N [--from-city C | --from-csv F --from-md F]
                                      [--keep-residence]
python -m gaworld.city knowledge <city> [--rebuild] [--offline]
python -m gaworld.city locale    <city> [--rebuild]
python -m gaworld.city region    <city> [--rebuild] [--offline]
python -m gaworld.city culture   <city> [--rebuild] [--offline]
python -m gaworld.city news <city> [--refresh] [--force] [--ttl-hours H]
python -m gaworld.city use <city> [--clear]
python -m gaworld.city delete <city> --yes
```

---

## 8. API Quick Reference

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/city` | City list + current selection + optional scale/template |
| GET | `/api/city/detail?city=<slug>` | Details of a single city (including administrative districts, history, and parsed path) |
| GET | `/api/city/catalogue` | List of available cities (including the **default world**, with population), for city/resident selectors |
| GET | `/api/city/agents?city=<slug>&q=&limit=&offset=` | Residents of that city (read the city package without going through run configuration); `city` omitted = default world |
| GET | `/api/city/agent?city=<slug>&id=<n>` | Individual resident: identity + nine state variables + original profile |
| GET | `/api/city/map?city=<slug>` | Map rendering data (tile_map + nodes + road network + rivers + subway), cached by mtime |
| GET | `/api/city/knowledge?city=<slug>` | City profile + the actual output of each of the four channels |
| POST | `/api/city/knowledge` | `{city, offline?}` Rebuild profile |
| GET | `/api/city/region?city=<slug>` | District profile + the four channels it drives |
| POST | `/api/city/region` | `{city, offline?}` Rebuild district profile and refresh event pool |
| GET | `/api/city/culture?city=<slug>` | Cultural profile + the four channels it drives |
| POST | `/api/city/culture` | `{city, offline?}` Rebuild cultural profile and refresh event pool |
| GET | `/api/city/news?city=<slug>` | News cache |
| POST | `/api/city/news` | `{city, force?, ttl_hours?}` Refresh news |
| GET | `/api/config` | Contains `city` (current) and `cities` (optional list, with population and map mode) |
| POST | `/api/run/start` | `config.city` Specify which city this run uses; an unknown slug or out-of-range Agent IDs returns 400 |
| POST | `/api/city/create` | `{name, scale?, offline?, force?, seed?, size?, preset?}`; if `description` or `image` (data URL) is provided, take the fictional route |
| POST | `/api/city/population` | Send `{city, size, preset?, seed?, replace?}` for direct generation or `{city, population_job_id}` to append a reviewed sample. The two modes are mutually exclusive. |
| GET | `/api/population/export` | Supply `population_job_id` and `format` (csv, md, json) to export that job's sample. |
| POST | `/api/city/agent` | `{city, name, age, gender?, job?, ...}` |
| POST | `/api/city/migrate` | `{city, agent_id, from_city?, rehome?}` |
| POST | `/api/city/select` | `{city}` or `{clear: true}` |
| POST | `/api/city/delete` | `{city}` |

Python：

```python
from gaworld.city import create_city, add_population, add_agent, migrate_agent, resolve_city

city = create_city("绍兴柯桥", size=None, offline=False)
add_population(city, size=200, preset="cn_county_town", seed=42)
add_agent(city, name="林素", age=34, job="社区医生")
```

---

## 9. Design Trade-offs

Why slugs for non-ASCII place names retain their original characters. There is no transliteration that can be done without introducing a dependency, while falling back to hashing turns `data/cities/` into a bunch of garbled directory names. `绍兴柯桥` is used directly as the directory name, making it human-readable.

Why scraping has a deadline. The `urlopen` timeout applies to each socket operation, and a slow mirror can exceed it by a wide margin. Public Overpass mirrors are often blocked or overloaded one by one; categorizing and polling each dead mirror individually can stretch city creation to tens of minutes. Therefore: stick to a known working mirror + an overall wall-clock budget, and fall back to a procedural map if it is exceeded—“building a city” is an interactive operation, and waiting 20 minutes is worse than getting a generated map.

Why a real map with no rivers truly has none. The map layer previously fell back to the sample Qiantang River when it could not find rivers in the OSM package, so Shaoxing (0 rivers in the OSM package) was covered with 2,794 water tiles (16%) and 15 conjured bridges—water blocked paths, bridges affected road-network decisions, and the prompt even told the LLM that the city had a river it had never had. Now, for a real map, “not found” means “none”; virtual maps retain the default (which was fabricated to begin with).

Why maps using the `@` instruction no longer inherit the default subway. The map layer originally fell back to the sample route when there was no `@metro`, so a village would inexplicably grow a subway, thereby contaminating `choose_transport_mode` and fares. Now: a map using the `@` instruction is explicitly declaring its own transit; if no transit is specified, there truly is none; old maps with no `@` instruction at all still use the default (the behavior of both submitted maps remains byte-for-byte unchanged).

---

## 10. Frequently Asked Questions

Q: City creation took a very long time. A: This is most likely because the Overpass mirror is unreachable. The log will print `overpass error via <url>`. The overall budget is 240 seconds; if it is exceeded, the system automatically falls back to a programmatically generated map. If you are in a hurry, use `--offline` directly.

Q: Too few nodes were captured. A: If there are fewer than 8, it is judged to be “too sparse to support a real map” and falls back. This is normal for small villages—the programmatically generated map from `--offline` is more like a place where people can actually live.

Q: City creation was interrupted with Ctrl-C, and trying again says it already exists. A: No. A directory without `city.json` is treated as debris left by the previous interruption and overwritten directly; `--force` is not needed. Only complete cities require `--force`.

Q: I changed the city, but the simulation still uses the old map. A: `use` writes the configuration and takes effect on the next run. A process that is already running will not switch maps midway.

Q: Can I commit the city package to the version repository? A: Yes; it is just a collection of text files. `data/cities/` is not included in `.gitignore`, so decide for yourself whether to track it—`profiles.md` may be large for cities with large populations.

---

## Related Documentation

- [Map Modes](../design/MAP_MODES.md) — the underlying differences and package formats between the two map types: virtual / real
- [Feature Overview](../FEATURES.md)
- [Parameterized Population Synthesis](../../gaworld/population/__main__.py) — `python -m gaworld.population --help`
