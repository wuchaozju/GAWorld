# Game Arcade (Agent Playground) Tutorial

> **Type**: Tutorial | **Status**: ✅ Available | **Updated**: 2026-11-11 | [Document Index](../README.en.md)
> English | [中文](PLAYGROUND_TUTORIAL.en.md)

> Play a round with the city's agents. The Game Arcade is the entry point, while each individual game has its own page.
>
> Lobby: `http://localhost:<port>/site/dashboard/games.html` (Console sidebar "Experiments → Game Arcade")
> Engine: `gaworld/apps/games_api.py` + `arena_api.py` + `disaster_api.py` + `warzone_api.py` + `rumor_api.py` + `duel_api.py` + `referendum_api.py` + `guess_api.py` + `novel_api.py` + `jury_api.py` + `commentary_api.py` + `roommate_api.py` + `whois_api.py` + `timeslip_api.py`｜
> Frontend: `site/dashboard/{games,persuade,disaster,rumor,jury,commentary,roommate}.{html,js}` + `games.css`｜
> Tests: `tests/test_{games,disaster,rumor,jury,commentary,roommate}_api.py`

---

## Contents

- [0. What Is This](#0-what-is-this)
- [1. Existing Games](#1-existing-games)
- [2. Persuasion Game: Five-Minute Walkthrough](#2-persuasion-game-running-through-it-in-five-minutes)
- [3. How the Persuasion Game Is Judged](#3-how-the-persuasion-game-is-evaluated)
- [4. Disaster Mode: Five-Minute Walkthrough](#4-disaster-mode-running-through-it-in-five-minutes)
- [5. How Disaster Mode Is Simulated](#5-how-disaster-scenarios-are-simulated)
- [6. Rumor Diffusion Bureau: Five-Minute Walkthrough](#6-rumor-spread-bureau-five-minute-walkthrough)
- [7. How the Rumor Diffusion Bureau Spreads Rumors](#7-how-rumor-spreads-in-a-game)
- [8. Two-Team Competition: Five-Minute Walkthrough](#8-two-team-competition-get-it-running-in-five-minutes)
- [9. How the Two-Team Competition Is Judged](#9-how-the-two-team-competition-is-judged)
- [10. Referendum Bureau: Five-Minute Walkthrough](#10-referendum-room-get-it-running-in-five-minutes)
- [11. How the Referendum Bureau Is Calculated](#11-how-the-referendum-room-is-calculated)
- [12. Guess-Who Game: Five-Minute Walkthrough](#12-character-guessing-game-up-and-running-in-five-minutes)
- [12.5 Novel Game: Let the City Residents Become the Protagonists](#125-novel-game-let-the-city-residents-be-the-protagonists)
- [12.6 Jury: Can Three Ordinary People Reach a Verdict?](#126-jury-can-three-ordinary-people-reach-a-verdict)
- [12.7 News Commentary: Let Residents Speak for Themselves](#127-news-commentary-let-residents-speak)
- [12.8 Roommate Mode: Have Several Residents Share an Apartment](#128-cohabitation-mode-several-residents-share-an-apartment)
- [12.9 Who Is Human: Can You Tell Residents from Humans?](#129-who-is-human-can-residents-and-humans-be-distinguished)
- [12.10 This Is My War: How to Divide People During a Siege](#1210-this-is-my-war-how-to-divide-during-a-siege)
- [12.11 Travel Through History: Let Residents Speak Naturally in Another Dynasty](#1211-crossing-history-let-residents-speak-naturally-in-another-dynasty)
- [12.12 Serial: Turn the City's Residents into a Television Series](#1212-serial-drama-filming-city-residents-as-a-show)
- [13. Programmatic Invocation: HTTP API](#13-programmatic-invocation-http-api)
- [14. Add a New Game](#14-add-a-new-game)
- [15. Troubleshooting Checklist](#15-troubleshooting-checklist)

---

## 0. What Is This

The Game Arcade is a collection of **interactive mini-games**: the opponents are not scripts, but real resident profiles from a city—occupation, personality, daily life, and values are all entered into the prompt, so asking two people the same question yields two different answers, and the same argument works on one person but is completely ineffective on another.

Its division of labor with other panels:

* To run a full simulation → `python generative_city_sim.py run`;
* To send a questionnaire to a group and aggregate the results → Group Interview (`docs/GROUP_INTERVIEW_TUTORIAL.md`);
* To play a round and see the outcome immediately → Game Arcade.

Game state **exists only in memory**. Restarting the dashboard clears the match records; games never write back to the city bundle.

**Exception: match archives.** After each round of the rumor diffusion game, referendum game, or disaster mode, an additional copy is stored in `output/games/<rumor|referendum|disaster>/<时间>-<job_id>.json` (the complete results + the provider called by that round; multiplayer servers also record who played). They are samples from GAWorld-Bench Track B’s “match layer”—three predefined patterns (referendum conformity, extreme panic being uncommon while mutual aid is common during disasters, and belief declining after debunking without reaching zero), each requiring at least **5 usable matches**; otherwise, abstain. The “Recent Matches” panel continues to show only in-memory matches; archives are read only by the evaluation system, and a write failure does not affect the match results. Evaluation method: `python benchmark/gaworld_bench.py --track B`; criteria and prompt clues for each pattern are shown in [`benchmark/GAWORLD_BENCH_DESIGN.md`](../../benchmark/GAWORLD_BENCH_DESIGN.md) Track B. For a match to count: the referendum must **not include a persuasive message** (a match with a message is persuasion, not conformity); the rumor match must include an actual debunking, and those being debunked must still believe it at the time. Rooms where “Who Is Human” is revealed are also stored in `output/games/whois/` for Track D statistics (see §12.9).

---

## 1. Existing Games

| Game | Gameplay | Page | Backend |
| --- | --- | --- | --- |
| Arena | A group of residents answer questions together and are ranked by accuracy + median completion time; the Top-K are retained and the rest are eliminated, after which replacements are added | `arena.html` | `/api/arena/*` ([Arena tutorial](ARENA_TUTORIAL.md)) |
| Persuasion Game | Ask a resident one question and chat with him within a limited number of turns to persuade him; win if his answer changes when asked again | `persuade.html` | `/api/games/persuasion/*` |
| Disaster Mode | A group of residents experience the same disaster and work through it scene by scene, observing changes in the distribution of actions, panic levels, and mutual aid rates | `disaster.html` | `/api/games/disaster/*` |
| This Is My War | A group of residents are trapped beside a warehouse and each day propose how to divide four types of supplies; everyone votes, and the proposal with the most votes is executed that day; observe who yields first and who is sacrificed (see §12.10 for details) | `warzone.html` | `/api/games/warzone/*` |
| Rumor Diffusion Game | A rumor spreads through acquaintances; observe the propagation tree, trust levels, who amplified it, and who stopped it | `rumor.html` | `/api/games/rumor/*` |
| Two-Team Competition | Two teams take on the same task but pursue opposing approaches; judges score each item without knowing the team names | `duel.html` | `/api/games/duel/*` |
| Referendum Game | A proposal with vested interests is first stated privately and then put to a public vote; observe shifts in public opinion and who changes their vote | `referendum.html` | `/api/games/referendum/*` |
| Mind-Reading Game | Read a profile and guess what choice someone will make in a dilemma; one model call per match; asking again reveals how stable the profile is | `guess.html` | `/api/games/guess/*` |
| Novel Game | Select 2–6 residents as protagonists, write an outline and a target word count, and write a novel starring them based on their profiles (occupation, age, speech style, and values) | `novel.html` | `/api/games/novel/*` |
| Jury | Write a case and select 3–5 residents as jurors; they discuss it for three rounds, then vote anonymously on guilty / not guilty and state their position on a sentencing question | `jury.html` | `/api/games/jury/*` |
| News Commentary | Provide a news item (a text passage or a URL), select 1–12 residents, and have each write a short comment in their own voice and choose a stance (support / oppose / neutral / question), then assign an intensity and end with a summary | `commentary.html` | `/api/games/commentary/*` |
| Cohabitation Mode | Select 2–6 residents, give them an apartment and an atmospheric prompt, and watch them move around different rooms, meet, and chat; dialogues and inner monologues appear above their heads, with an event stream and mood / relationship dashboards alongside | `roommate.html` | `/api/games/roommate/*` |
| Who Is Human | Residents and real people join the same anonymous group chat, with only numbers displayed for each person; they speak simultaneously for several rounds, after which each real person marks the other accounts as “Human / Resident”; after the reveal, see how many people the residents fooled. **The only multiplayer game**: real people join by seat link | `whois.html` | `/api/games/whois/*` |
| Travel Through History | Select 2–8 residents and drop them into a critical moment in a real dynasty (the An Lushan Rebellion, Wang Anshi’s reforms, the eve of the War of Resistance against Japan……); for each resident, write one line of dialogue in an “ancient voice” + one “modern inner monologue” (see §12.11) | `timeslip.html` | `/api/games/timeslip/*` |
| Serial Drama | Choose the leads (2–6 people) + the theme (one of 9 built-in options or a custom one-sentence theme); the model writes a season-long serial drama based on their profiles, organized by shot (scene / time / shot type / visual prompt / dialogue / duration / transition); visual prompts can be fed directly to Kling / Sora / Veo / Hailuo (see §12.12) | `serial.html` | `/api/games/serial/*` |

The Arena still uses its own `/api/arena/*` namespace—the game area merely brings it under the same entry point, without changing a single interface. All new games are placed uniformly under `/api/games/<game>/`. Disaster Mode, This Is My War, Rumor Diffusion Bureau, Two-Team Competition, and Travel Through History are relatively large; their logic is placed under `gaworld/apps/disaster_api.py`, `warzone_api.py`, `rumor_api.py`, `duel_api.py`, and `timeslip_api.py` respectively, while `games_api` only provides a forwarding layer and two shared components: `persona_block()` (profile preface) and `first_json_object()` (extracts structured replies from the model’s output). **Cohabitation Mode is the only long-session game**—all other games hand their results to the frontend after a single round; it keeps the session in memory, and the frontend repeatedly pulls it by tick. An overview table (grouping games by “question shape” and giving each game a one-sentence description) is available at [`docs/GAMES_OVERVIEW.md`](GAMES_OVERVIEW.md).

---

## 2. Persuasion Game: Running Through It in Five Minutes

1. Open the lobby and click “Persuasion Game”.
2. Select a **city** and an **opponent** on the left (the dropdowns include age / gender / occupation, making it easy to choose someone you think will be easy to persuade).
3. Write a **question with selectable stances**—“support or oppose,” “move or stay.” Open-ended questions (“What do you think about urbanization?”) cannot be evaluated for changed answers when asked again.
4. Set the **maximum number of chat rounds** (default 5, maximum 20). One round = you say something + the opponent replies.
5. Click “Start This Round.” The opponent’s first answer will appear at the top of the conversation area, and **the entire round uses it as the baseline**.
6. Chat. `Ctrl/⌘ + Enter` Send. The remaining number of rounds is displayed in the upper-right corner.
7. When the final round is used up, the game will **automatically ask again and settle the result**; to stop early, click “Ask Again and Settle.”
8. The results panel shows the initial answer, the follow-up answer, the judge’s one-sentence rationale, and the outcome.

“Recent Games” in the lower-left lists all games played during the current dashboard run; click an entry to review it.

**Number of LLM calls per game**: 1 (opening) + number of chat rounds (1 per round) + 2 (follow-up + judge).

---

## 3. How the Persuasion Game Is Evaluated

All three prompts are in `gaworld/apps/games_api.py`:

* **Opening** (`_opening_prompt`): profile + “Answer from your own perspective; give the answer first, followed by the rationale, within 120 characters.”
* **Response for each round** (`_reply_prompt`): profile + the original question and answer + the complete conversation history + an explicit stance constraint—“Only give in if the rationale genuinely fits your circumstances, values, and interests; otherwise, stick to your position and clearly explain why you disagree. Do not agree merely to be polite.” Without this constraint, the model will simply go along with the player throughout, leaving the Persuasion Game with no challenge.
* **Follow-up + judge** (`_final_prompt` / `_judge_prompt`): ask the original question again, then have the judge compare the initial and final answers and output only `{"changed": bool, "reason": "..."}`. The evaluation rules are hard-coded in the prompt: only a **change in the core conclusion** counts (yes→no, support→oppose, choose A → choose B); changes only in wording or tone, or concessions that leave the conclusion unchanged, do not count at all.

The temperatures are separate: residents speak at `0.7` (to sound human), while the judge uses `0.0` (to remain consistent). If the JSON returned by the judge cannot be parsed, the result is **judged as not persuaded**—better to miss a successful persuasion than hand out a free win.

Profiles come from `gaworld.interview.roster`: `load_population()` provides the identity line, while `profile_block()` provides the person’s entire profile from profiles.md (truncated to 1,500 characters; personality and values come first, since they determine how easy the person is to persuade).

---

## 4. Disaster Mode: Running Through It in Five Minutes

1. Open the lobby and click “Disaster Mode”.
2. Select a **city** on the left, then check the **participating residents** (up to 12 people; you can also click “🎲 Random 6”). The more diverse the group, the better—retirees, parents with children, small business owners, and others will react very differently.
3. Choose a **disaster**: earthquake / pandemic / war / flood / blackout, each with three acts already written; or choose 「✍️ Custom disaster」 and write your own name and scenario (**one act per line**, up to 3 acts).
4. Choose **how many acts to simulate** (2 by default). One act = one model call per person.
5. Click 「Start simulation」. This is a background job, and the progress bar advances through `人数 × 幕数`.
6. When it finishes, the right side shows: a **city brief** (an overall observation), four summary metrics, and, for each act, the original scenario, action distribution bars, and a card for each person (action label / specific approach / verbatim response / panic value / whether they can still care about others).

「Recent simulations」 in the lower left lists the runs completed during this dashboard session (up to 20); click an entry to review it.

**LLM calls per simulation**: `人数 × 幕数 + 1` (the final call generates the city brief). 6 people, 2 acts = 13 calls.

---

## 5. How disaster scenarios are simulated

One model call per person per act, followed by a brief. Results come from character responses and code-based statistics, with no judge. From 2026-11-10, new results are marked as `disaster-2`.

```json
{"action":"保护家人","secondary_actions":["转移财产"],"detail":"先把孩子带到安置点，再搬重要证件","panic":3,"help":false,"say":"孩子先跟我走。"}
```

Primary actions include avoiding danger and fleeing, stockpiling supplies, helping others, seeking help, continuing normal life, gathering information, protecting family members, transferring assets, and waiting for official notices. Secondary actions are retained separately and are not counted again in the primary-action histogram.

| Metric | Definition |
| --- | --- |
| Response count | Number of residents × number of stages, including failed attempts; this is not a count of unique people |
| Out-of-family mutual aid rate | `help=true` responses ÷ valid Boolean mutual-aid responses. Protecting family members is recorded as a separate action; this does not mean mutual aid was successful |
| Average panic | Sum of valid integer ratings from 1—5 ÷ number of valid ratings; self-reported by the modeled character, not a validated psychological scale |
| Action distribution | Valid primary-action responses. Valid but unclassifiable actions may be classified as other; parse failures are listed separately |

Panic anchors: 1=calm and able to organize affairs; 2=concerned but able to act according to plan; 3=anxious and affected in judgment; 4=strongly frightened and unable to concentrate; 5=extremely panicked and unable to act in an orderly way.

Each field is validated independently. Missing, out-of-range, non-integer, or non-finite ratings are not filled in as 3; missing mutual-aid responses are not filled in as false. When there is no valid denominator, `—` is shown. Both the page and Markdown export list the denominator, parse failures, missing fields, and fault-tolerance recovery counts. Limited formatting issues such as single quotes or trailing commas can be recovered; original responses appear only in parse diagnostics and are not presented as the character’s verbatim words.

Built-in disasters read the selected city’s existing `region.json`: floods use different per-act scenarios for mountainous areas, coastal areas, and water towns, while other disasters add geographic constraints. No data is fabricated online; where regional data is missing, a generic hypothetical scenario is used, and custom scripts retain their original text. Geographic bases and sources are recorded in the results; these are simulation conditions, not actual disaster conditions.

Social messages come only from participating relationship edges: archived `kind=agent` relationships from the selected city or current world are read first, and when they are missing, connections are inferred from shared addresses, shared travel, or the same age and explicitly marked as inferred. Shared surnames are not treated as evidence of kinship, and population-wide statistics are not described as each individual’s neighbors. Everyone receives only the specific words and actions from the previous act, preventing appearance order from affecting information in the current act; blackouts or network outages block remote channels until explicitly restored. Visible contact between people sharing an address remains available, as a simplifying assumption. Results preserve relationship sources, message channels, recipients, and undelivered events, all of which can be viewed on the page and in exports.

The brief uses valid statistics; if generation fails, other results are not lost. Resident temperature: 0.7; brief temperature: 0.3. Legacy records are not automatically repaired or recalculated and are labeled with the legacy measurement basis. Baseline reports must not mix different mechanism versions, and panic and mutual aid are each calculated using valid fields.

---

## 6. Rumor Spread Bureau: five-minute walkthrough

1. Open the lobby and click 「Rumor Spread Bureau」.
2. Select a **city** on the left and click 「🎲 Randomly select two neighborhoods」. The resident list is grouped by **neighborhood**; click a group heading to select the entire group.
3. The **relationship network** for this group is drawn immediately on the right—this step requires no model calls, so you can see the graph while selecting people. Below it, it will say 「N relationships」; if someone has no relationships, it says so directly (messages cannot reach them).
4. Select a **rumor**: tap water contamination / the bank is going bankrupt / grain prices will double / the school is relocating / the typhoon is being concealed, or 「✍️ Write your own」—write a sentence as if sharing it in a group chat.
5. The **first person to hear it** can be left unselected: by default, the system selects the person with the most relationships, then selects someone **who is not their acquaintance**, so that both neighborhoods are selected.
6. Click 「Release this rumor」. When it finishes, the right side shows: the relationship network (with propagation arrows overlaid, filterable by round), four metrics—reach / belief / average trust / largest spreader—a diffusion bar for each round, a card and verbatim responses for each person, and a propagation brief.

**LLM calls per simulation**: **the maximum is number of people × 2 + 1**, regardless of the number of rounds—each person can speak at most once, and only someone who “believed it and was then confronted with a face-to-face rebuttal” can speak once more. 7 people require at most 15 calls.

**How many people can be selected** (cap removed starting 2026-10): the backend no longer hard-limits the number of residents (the `MAX_AGENTS` constant has been changed to `0=不限`, with `CONFIG["games"]["rumor"]["max_agents"]` available as a fallback). The actual limit is determined by the **account’s daily LLM quota** (`gaworld.accounts.usage`)—a single account is rejected once it has used up its daily quota. The cost formula is unchanged: one game ≈ 80 people ≈ 161 calls, which is enough for one or two games under a normal quota. In research/demo scenarios, the deployer can set another cap in `dashboard_config.json`. Single-player mode has no quota system and runs until the LLM endpoint rejects the request.

**How many rounds will it run?** There is no fixed N; it depends on who can still receive messages. This is a wavefront (advancing along the frontier of acquaintances): each round processes the people reached by the previous wave, and their decisions send the message to newly acquainted people in the next wave; it stops when no one is newly reached in the next round. Thus, the number of “propagation rounds” is determined by graph density and who is willing to forward—typically, the entire graph is covered in 1–2 rounds (everyone in one community is neighbors with everyone else, so it takes only one hop); with two communities and sparse relationships, it can sometimes run for 3–4 rounds. The 5-round cap is essentially never reached and serves only as a fallback. **This means the “maximum number of rounds” in the interface is an upper bound**—the actual number of round bars may be lower; if no new people are reached in the second wave when the game starts, the interface will show only 1–2 round bars.

---

## 7. How Rumor Spreads in a Game

**The relationship graph is inferred, not grown by the simulation.** The city package contains only identities, with no edges between residents: acquaintance relationships grow in memory only after the simulation starts, and those persisted in `output/memory/` are mostly ghosts (relatives and friends outside the city), with no city affiliation—agent #13 is two different people in two cities. Therefore, the graph is reconstructed from the profiles as follows:

| Condition | Relationship | Closeness |
| --- | --- | --- |
| Same community + same surname | Relative | 0.9 |
| Same community | Neighbor | 0.55 |
| Both students and age difference ≤ 3 | Classmate | 0.5 |
| Same occupation (excluding the broad categories “unemployed / retired / student”) | Colleague | 0.5 |
| Age difference ≤ 3 (across communities) | Same-age acquaintance | 0.25 |

Each person retains at most 6 relationships (trimmed after sorting by closeness, age difference, and id); otherwise, “everyone in the same community knows everyone else” would turn the graph into a single mass where the rumor spreads in one hop. **The same group of people always produces the same graph**, making games comparable. “Unemployed / retired / student” are not considered colleagues—otherwise, a quarter of the people in a typical city package would all end up in the same office.

**The model decides whether to propagate; the graph decides whom to propagate to.** Each person returns only a small JSON:

```json
{"belief": 72, "action": "转发", "say": "听说那家小银行下周就要关门了，有存款的赶紧去取。"}
```

`action` can only be **forward / verify privately / debunk / ignore**, and the graph then determines where it goes:

* **Forward** → up to 4 acquaintances with the highest closeness who have **not yet heard it**;
* **Verify privately** → the **one** closest person who has not yet heard it (so “verification” is itself a form of propagation—the person being asked now knows about the incident);
* **Debunk** → all acquaintances;
* **Ignore** → the chain ends there.

Letting the model choose the names would only introduce hallucinated names and an extra lossy mapping layer. With this separation, the propagation tree is a property of the city, not a reflection of the model’s ability to remember names.

**Each person speaks only once, with only one exception**: someone who believed the rumor and was subsequently debunked face-to-face may speak one more time. Without this exception, “debunking” would be an option with no consequences. Costs are therefore capped at `人数 × 2 + 1`.

**A “round” is a wave, not a fixed turn.** After processing each round, the engine identifies the people newly reached in that wave; the next round processes only them. As a result, a game usually shows only 1–2 round bars (everyone in one community is neighbors with everyone else, so one hop provides full coverage). To see 3–4 rounds, you need two communities plus a set of people with relatively sparse relationships, or at least one debunker who sends the message back to someone who has already heard it but does not yet truly believe it.

**Degree of belief is separated from propagation behavior.** New results are tagged with `rumor-2`. The four behavior options remain unchanged, and `motive` is added: believe the content, remind friends, joke around for entertainment, social interaction, express emotion, seek verification, correct information, or do not participate / leave unspecified. Forwarding is not required, and “not believing means not forwarding” is not enforced. For example:

```json
{"belief":2,"action":"转发","motive":"娱乐玩梗","say":"明天零下32度？企鹅要来上班了哈哈。"}
```

Recipients see the statement and its source, rather than seeing the original rumor again at every hop. The sender’s self-reported internal motives are retained in the audit record and are not directly disclosed to recipients; recipients decide for themselves whether a joke is recognized. Results preserve each round’s statements and motives, received messages, and the specific content of every propagation.

**Social proof uses the previous-round state of neighboring nodes.** Global counts from other communities are not disclosed to people who do not know them, nor are people who speak later in the same round given a statistical advantage from counts generated earlier in that round. The relationship graph remains a hypothetical network inferred from profiles; labels such as “relative” in the graph do not validate real-world relationships.

The page and export separately show the number of people who believe it, the number who forwarded because they believed it, the number who forwarded it as a joke, and the number who forwarded it without believing it. The last three are deduplicated by residents who met the condition at least once and may overlap; the final motive distribution and round-by-round records are retained. Forwarding itself does not prove belief, and offline testing cannot prove equivalence with spread among real-world populations.

**Parsing tolerance** supports text around JSON, extra closing brackets, and limited single-quote/trailing-comma repairs. If parsing fails, it does not propagate the error or display the raw JSON as a resident’s words.

---

## 8. Two-Team Competition: Get It Running in Five Minutes

1. Open the lobby and click 「Two-Team Competition」.
2. Select a **city** and **task** on the left: adding elevators to old buildings / implementing waste sorting / evacuating residents before a typhoon / small factories cannot find workers / saving foot traffic for street shops / getting children to put down their phones, or 「✍️ Write Your Own」.
3. After selecting a task, **the two teams’ approaches** are filled in automatically—built-in tasks come with a pair of opposite approaches (top-down vs. bottom-up, punishment and monitoring vs. rewards and guidance, forced relocation vs. mobilization and persuasion…). You can edit them directly; **once edited, the match runs as a custom task**.
4. Set the **number of rounds** (default 2, maximum 3). In the first round, each team works behind closed doors; from the second round onward, they can see their opponent’s plan.
5. **Assign teams**: click 「A」 or 「B」 on the resident list to assign someone to a side, and click again to cancel; or click 「🎲 Randomly Assign Teams」. Each team can have up to 5 people, with a combined maximum of 10 across both teams. The left side shows in real time how many model calls this match will require.
6. Click 「Start Match」. When it finishes, the right side shows: the scoreboard, an item-by-item scoring table (A grows leftward and B grows rightward), the two plans side by side (one-sentence strategy + steps + the largest risk they identified themselves), and the move and confidence level contributed by each team member.

**How many LLM calls does one match require**: `轮数 ×（人数 + 2）+ 1`. 6 people competing for 2 rounds = 17 calls.

---

## 9. How the Two-Team Competition Is Judged

**Approaches are hard constraints, not flavor text.** If you only tell the model 「your team leans toward incentives」, both teams will produce the same 「multi-stakeholder coordination and stronger publicity」, making the competition meaningless. Therefore, each team member’s prompt **explicitly names the opponent’s approach and strictly prohibits it**: 「The other team is taking the completely opposite approach (X). You may not use that approach, and you do not need to speak positively for them either.」 This is the same kind of intervention as 「most people are not cautious」 in the rumor scenario—both work against the model’s default tendency to please people.

**Both teams see the same snapshot.** They can see their opponent’s plan from the second round onward, which is what makes it a competition; however, the opponent’s plan is captured **at the start of that round**. Otherwise, if Team A runs first and Team B runs second, Team B sees the plan Team A has just completed, while Team A sees only the old plan—the winner would be determined by turn order rather than by the approaches themselves.

**The judges do not know which team is which.** The two plans are relabeled as 「Plan 1 / Plan 2」, and their order is shuffled randomly for each match, so position bias and name bias such as 「bottom-up sounds more advanced」 cannot attach to a particular team. The shuffled order is shown in the results (`verdict.order`) and displayed on the page so you can verify it yourself.

**The judges only provide scores; we do the addition ourselves.** Four dimensions are scored from 0–10: goal achievement, feasibility, cost, and side effects (the last two assess 「how good this plan is」—the lower the cost and the fewer the side effects, the higher the score), for a maximum of 40 points. **The winner is determined by the total score**, while the winner identified by the model is retained alongside it as `judge_said`. When the two disagree, the page highlights them in red—which usually means the two plans were genuinely very close, rather than that there were minor flaws to smooth over.

The team-member layer is not ceremonial: each person proposes a move based on **their own profile** (their occupation, connections, and how the issue affects them), and they can also say 「this approach will not work for our team in my case」 and assign a low confidence score—the team leads are required not to pretend such obstacles can be overcome when aggregating the proposals. Thus, the same approach produces different plans when one team consists entirely of officials and the other consists entirely of shop owners.

---

## 10. Referendum Room: Get It Running in Five Minutes

1. Open the lobby and click 「Referendum Room」.
2. Select a **city** on the left and check the **people participating in the vote** (up to 14; 「🎲 Random 8」 is also available). The more diverse the group, the better—retirees, people with mortgage payments, and small business owners all have entirely different stakes in the same proposal.
3. Select a **proposal**: waste transfer station siting / property management fee increase / vehicle restrictions in the old city / school district rezoning / wet market renovation, or write your own. **The only rule for writing a proposal: someone has to lose.** A proposal where nobody loses will pass 14:0 and reveal nothing.
4. **Messaging framing** may be left blank. This is your hand: a single sentence posted in the group before the official vote.
5. Click 「Put to Vote」. When it finishes, the right side shows: a result banner (passed / rejected + vote count + margin), two comparison bars labeled 「private → official」, people who changed their votes and their verbatim comments, everyone’s card, and a voting brief.

**Suggested approach**: run the same group on the same proposal twice—once with no messaging framing and once with it. The difference in the vote totals between the two runs is the weight of that sentence. Note that it **may be negative**: during my actual run of 「property management fee increase」, I wrote 「If property management fees do not rise, the elevator must stop for two months. How are elderly residents supposed to get downstairs?」 Two residents directly cited 「this is moral coercion」 in their voting reasons, and the only undecided person consequently shifted to opposing it.

**How many LLM calls does one match require**: `人数 × 2 + 1` (one private round + one official round + the brief). 8 people = 17 calls. Votes that fail to parse are automatically asked again, and that retry is not counted.

---

## 11. How the Referendum Room Is Calculated

**Private first, then public.** Asking only once is not a vote; that measures the personas themselves. Only with an intervening round of "seeing what others chose" can we distinguish 「what they think」 from 「how they vote after knowing they are in the minority」—the latter is what an actual vote ultimately determines.

**The intermediate screen is free.** The official voting prompt contains three things, all drawn from data already collected, with no additional model calls:

* **Vote count**: “Now everyone’s views are on the table: 3 in favor, 4 opposed, and 1 abstaining.”
* **The loudest voices on each side**: In the private round, pick the two most committed people on each side and quote them verbatim. Choose by commitment rather than by social ties—this is a public setting, where the loudest voices set the tone.
* **Your messaging framing** (if you wrote one), and explicitly phrase it as “someone posted this sentence in the group chat and by the elevator,” so it won’t be treated as fact.

**Every vote is `{stance, strength, say}`**, and stance can only be support / oppose / abstain, so vote counts, margins, shifts, and polarization can all be calculated directly from the votes without a judging model.

Two easily overlooked pitfalls have both been addressed in the code:

* **“Not support” contains “support.”** Pure substring matching would record it as a vote in favor—the worst possible error, because a 5:1 result looks perfectly reasonable. Negation is therefore checked first.
* **If one vote cannot be read = the statistics are contaminated.** In disaster mode, a parsing failure only ruins one bar in the chart, but in voting it simultaneously changes the vote count, margin, and shift. Therefore, the referendum board **re-asks once if parsing fails** (other games do not re-ask), and only records “other” if both attempts fail, without counting it for either side.

**Abstention is a position, not an absence**: someone who explicitly says they are not taking a side is, in themselves, a source of information.

---

## 12. Character-guessing game: Up and running in five minutes

1. Open the lobby and click “Character-guessing game.” The page deals the cards directly, and **dealing requires no model call**.
2. On the left is the person’s **profile** (the identity line + the section from profiles.md, truncated to 700 characters); on the right is a binary question with three or four options.
3. After reading the profile, choose the option you think they will select. Only then is this game’s single model call used.
4. Reveal: which option they chose, why they chose it, and whether you guessed correctly. The scoreboard at the top updates your accuracy rate, win streak, and best win streak.
5. **“🔁 Ask them again”**: Ask the same person the same question, up to three times. Three identical answers mean the profile can withstand the question; three different answers mean the profile is too thin to support it—this score goes into the scoreboard’s “Profile stability” column.

Two real-run examples: a 70-year-old retired resident answered D / B / B three times for “Renovation upstairs” (unstable), while an office worker answered B three times for “Two jobs” (stable). This provides persona consistency data as a byproduct, and the evaluation in `benchmark/` can be used directly.

**Cost**: 1 call per game, plus 1 additional call for each repeat question. It is the only game here you can casually play a couple of rounds of.

---

## 12.5 Novel game: Let the city residents be the protagonists

1. Open the lobby and click “Novel game.”
2. Choose a **city** and **protagonist group** on the left (2–6 people). Here, every resident becomes a named character in the novel—their occupations, ages, speech styles, and values all enter the main text, so choosing different people produces a different story.
3. Choose a **writing style** (realism / warm slice-of-life / mystery / urban romance / light comedy), or write your own. A custom style also prompts you to choose a perspective (third person / rotating first person / omniscient).
4. Set the **target word count** (default 10000, minimum 1000, maximum 80000). The model automatically divides the work into chapters based on the word count, generally 8–15 chapters.
5. Optional: Fill in the **title** and **story outline**. Use a paragraph or two to explain the core situation, key turning points, and desired ending atmosphere—you can leave room for the model to improvise, but providing an outline will make it more closely match the direction you want.
6. Click “Start writing.” This is a background task. **Once the progress bar finishes**, the full novel appears in the right column: cover + core situation + character tags + table of contents + chapter text.
7. Each card lists the chapter title, synopsis, word count, and characters appearing in the chapter. Click “Download Markdown” in the bottom-right corner to take the entire book with you.
8. Switch the tab in the upper-right corner to “📊 Story Arcs” to view three charts:
   - **Chapter flow**: Each chapter is a node, with width = word count and shading = number of characters appearing. Click a node to jump to the corresponding chapter.
   - **Character arcs**: The horizontal axis shows chapters, and the vertical axis shows each character’s “presence intensity” (0–100) in each chapter. You can read the protagonist’s growth curve at a glance.
   - **Co-appearance relationships**: Shows who most frequently appears together, with line thickness = number of shared chapters.

**Cost**: 1 (character assignment) + 1 (chapter outline) + N (one per chapter) + 1 (cover summary) model calls. 10,000 characters and 8 chapters ≈ 11 calls; 30,000 characters and 15 chapters ≈ 18 calls. It takes one or two minutes and is one of the more demanding games here.

**Why character assignment and the chapter outline require two separate calls**: A single call would restrict the characters to those already named in the outline—if you write “an older male neighbor,” female neighbors would quietly disappear. Two calls protect the locked-in protagonist group and place the model’s ability to fill out the plot where it belongs.

**Why each chapter uses one call instead of being split by scene**: Splitting scenes is free, but every additional call introduces another layer of context drift per chapter; one call per chapter balances “coherence + length.” Only long chapters (≥ 8000 characters) need to be split by scene, which can be implemented later.

---

## 12.6 Jury: Can three ordinary people reach a verdict?

1. Open the lobby and click “Jury.”
2. Choose a **city** and **case** on the left: 6 built-in cases (Old Wang moving his car, dispute over a vegetable garden, neighbor using the Wi-Fi, square-dance noise, reporting a colleague, and a wrongly delivered food order), or select “Write your own” and fill in the **case name / defendant / case details** yourself.
3. Select the **second question**: besides “guilty / not guilty,” each juror also takes a position on a sentencing dimension. The menu provides three presets—literal sentence, sympathy for the defendant, and potential for rehabilitation. Choose one that directly influences how jurors write their reasoning.
4. Set the **number of discussion rounds** (default 3, maximum 5). In each round, every juror speaks once, and in later rounds they can hear all previous statements.
5. Choose the **jurors** (3–5 people). On the left is a simple checkbox panel—the jury is one group, with no distinctions among members. Click “🎲 Fill Randomly” to fill it in one click.
6. Click “Start Trial.” This is a background task. **Once the progress bar has finished**, the right-hand column displays the following in order:
   - **Verdict card**: vote counts for “Not Guilty vs. Guilty” + verdict direction + median confidence + degree of disagreement among opinions (maximum confidence − minimum confidence).
   - **Sentencing table**: displays the median response to the second question, solid votes, and vote distribution.
   - **Trial transcript**: everything each juror said in each round, arranged chronologically for easy review of who was persuaded first.
   - **Anonymous voting**: each ballot shows only its stance and reasoning, without exposing the juror ID; at the end, the ballots are grouped by support / opposition.
7. Click “Download Markdown” in the upper-right corner to export the entire trial.

**Cost**: `轮数 × 陪审人数 + 1` model calls. 3 rounds, 3 people = 10 calls; 3 rounds, 5 people = 16 calls. This is a moderately priced game here.

**Why the same juror cannot appear twice**: a juror’s statements enter the next person’s prompt. If the same person’s ID appears twice, the second round treats their own previous-round statement as someone else’s—and one person’s position may be repeatedly compounded in the verdict.

**Why the verdict is calculated with code rather than evaluated by the model**: letting the model serve as both juror and judge causes “stance + winner” to collapse into a single call. The model tends to favor the majority, causing minority votes to be swallowed. Each juror submits a structured ballot, while the statistics (majority vote, median confidence, maximum-minus-minimum difference) are calculated by backend code—if the model says “I am guilty” but confidence is only 30, the statistics treat that ballot as “not counted.”

**Why the default is the presumption of innocence**: all built-in cases use `starting` “presumption of innocence,” as do custom cases. Even if the vote is exactly tied, the verdict card still shows “Not Guilty”—ensuring that a jury can convict only by majority, rather than accidentally convicting through a tie. Models are easily induced to side with the majority, so defaulting a tie back to the starting point provides a safeguard against that tendency.

---

## 12.7 News Commentary: Let Residents Speak

1. Open the lobby and click “News Commentary.”
2. Select a **city** on the left—residents come from this city. Empty = default world.
3. Write the **main news item**. The default is “Paste Text” mode: enter a title (optional) + body text. Click “🔗 Provide URL” to switch to URL mode and enter a `https://` link—the server uses `gaworld.io.web_scrape.fetch_news_excerpt` to fetch the article. If it cannot retrieve the article, it falls back to the body text you provided and displays a “⚠ URL fetch failed” notice in the card area.
4. Add **related news** (optional, up to 5 items). Click “➕ Add Related News Item” to append more; each item can likewise use either “Paste Text” or “Provide URL.” They **appear only as background in the prompt** and do not independently produce a stance / intensity / short comment. All comment cards always target the first main news item.
5. Choose the **residents** (1–12 people). Click `🎲 随机 6 人` to fill the selection in one click; click “Clear” to start over.
6. Click “Let Them Speak.” This is a background task—**once the progress bar has finished**, the right-hand column displays the following in order:
   - **Original news card**: title + body text + source (pasted / URL) + fetch error (if any) for the main news item.
   - **Related reading**: a list of all additional news items (title + source + link / fetch error), which do not affect the comments.
   - **Overview**: a paragraph describing this group’s overall reaction to the main news item—which view dominates, what tends to be overlooked, and whether there is tension between people’s reactions.
   - **Overview metrics**: participant count / number who spoke / average intensity / the most steadfast person.
   - **Stance distribution bar**: a horizontal bar chart of the four stances plus the fallback “Other.”
   - **Individual comment cards**: sorted by intensity. Each card shows the stance label, verbatim comment, occupation, and intensity bar (●○○○○…, 5 levels).
7. Click “Download Markdown” in the upper-right corner to export the entire discussion—the export includes a separate “Related Reading (Background Only)” section.

**Cost**: `人数 + 1` model calls. Each person makes one statement, plus one overview at the end. Related news **does not increase the number of calls**—it only uses the prompt’s character budget, with each item truncated to at most 280 characters and at most three included in the prompt. 12 people + 5 related items = 13 calls.

**Why “Main News” Is a Separate Shape**: the comment section is a map of minority opinions based on each person’s own view, not a propagation graph. The first item is the anchor for “which event are they commenting on?”; the items that follow merely help residents understand “what context is this event situated in?” If you also want to see how the same group of residents feels about two different news stories, the cleanest approach is to start another round—having one person write a comment on each of the two stories would flatten them into an “average stance,” thereby losing information.

**Why URL fetching failures don’t stop the run**: Fetching is performed by `fetch_news_excerpt` through `GuardedSession`. If it fails, `fetch_error` is honestly written into the result, and the prompt also tells the resident, “The topic is here, but the main text couldn’t be fetched.” In this case, the prompt contains only the title, and everyone still states their position as usual, though the quality of the commentary will suffer. A URL won’t turn a run into a blank slate.

**Why the prompt explicitly includes “only comment on the main news”**: Without this constraint, related readings can induce the model to “write a paragraph about each of the two news stories”—models are very good at splitting one prompt in half and then commenting on each side in only half a paragraph. This failure path, where the prompt degrades, is more common than model degradation, so the constraint is pinned directly in the prompt.

---

## 12.8 Cohabitation mode: Several residents share an apartment

Every other game in the game area follows “run a round → produce results → finish.” Cohabitation mode is the only **long-running** game: the session stays resident in server memory, and the front end repeatedly pulls each tick. Each tick simulates 5 minutes of virtual time until the player clicks “End” or reaches the deadline in `max_hours`.

### Five-minute walkthrough

1. Open the lobby and click “Cohabitation Mode.”
2. Select the **city** and **residents** on the left—2–6 residents, checked from the dropdown. Each resident is automatically assigned to the master bedroom or second bedroom (the first resident to choose gets the master bedroom, and the others get the second bedroom). The remaining rooms (kitchen, living room, study, bathroom, balcony, and hallway) are shared.
3. Write an optional **apartment atmosphere**, such as “Three programmers share the apartment and take turns cooking on weekends”—this sentence is written into each resident’s prompt so they know what atmosphere they are in.
4. Adjust the **pace**: by default, 1 tick = 5 minutes (1 virtual hour = 12 ticks). Change it to 10 minutes per tick to advance in half-hour increments.
5. Adjust the **maximum duration**: 6 hours by default; set it to 24 to create “a full weekend.”
6. Click “🛋️ Start Cohabitation”—an **SVG apartment floor plan** appears in the right panel (with hand-drawn kitchen stove, sofa, bed, bookshelf, and potted plants), and each person’s avatar is a circle + emoji in the room where they are.
7. After startup, it is **paused** by default—click “▶ Continue” in the lower left to let time move. The front end pulls a tick every 1.5 seconds; to control the pace yourself, step forward with “+1 tick” or jump ahead half an hour with “+6 ticks.”
8. Whenever two people are together in a non-private room, the model makes a **single call** to write a dialogue segment + both characters’ inner monologues + mood / relationship deltas:
   - **Above the canvas**, two speech bubbles automatically appear (one pair per person: “what was said” + “💭 left unsaid”).
   - The **Current Conversation panel** (above the event stream) displays the entire exchange turn by turn—with an emoji, name, and one line of dialogue per row. The latest turn is placed at the top, and new dialogue automatically scrolls to the top.
   - **The bubbles highlight in alternating turns** (one every 2 seconds), while people not on stage become semi-transparent and float in the background, making it easy to see at a glance “who just said what.”
   - The **Event Stream** on the right appends a row in reverse chronological order—who is in which room, what they discussed, mood ↑↓ / relationship ↑↓.
   - The **Dashboard** in the lower right updates in real time: a mood bar for each person + an N×N relationship matrix + cumulative statistics (X interactions · Y movements · Z total events).
9. **To influence the story, click the furniture.** The mouse pointer on the canvas becomes a hand cursor. Clicking any sofa / television / bed / stove / desk… opens a small window for selecting which resident should go there and what they should do (for example, “Xiaoming goes to watch TV”). After the selection, the resident immediately walks there and performs the corresponding activity, while the event stream and conversation panel refresh in sync. This is a **player instruction**, distinct from interactions triggered automatically by system ticks—mood will be slightly deducted (loss of autonomy), but you can use it to push residents into each other’s paths and bring them together for a conversation.
10. When you have had enough fun, click “⏹ End Cohabitation” to freeze the session; alternatively, let it run naturally until the deadline (the virtual clock will display “Ended”).
11. Click “⬇ Export Markdown” at the top to write the entire cohabitation session into a document and take it away.

### How it works

Cohabitation mode is the only **event-driven, long-running LLM invocation**:

* **Three things happen on every tick**: (1) Each resident selects an activity + room based on the current virtual hour; (2) mood decays toward 0 (`-0.02`/tick), and relationship decays toward 0 (`-1`/tick), with an **activity-driven mood nudge** (eating +0.08, reading +0.03, spacing out -0.04, being with a companion +0.015)—**these two steps involve zero model calls**; (3) scan all “pairs sharing a non-private room” and probabilistically decide whether to trigger an interaction.
* **Trigger probability = `BASE_INTERACTION_PROB = 0.55` × activity adjustment × room adjustment × relationship bonus**:
  - Both are doing a “solitary activity” (reading / napping / practicing the piano…) → × 0.15 (they are unlikely to chat).
  - One is alone and one is active → × 0.45.
  - In the kitchen → × 1.3 (a natural excuse to cook). On the balcony → × 1.15. In the hallway → × 0.6 (just passing through).
  - For every 200 points of existing affinity, the probability changes by ±0.2.
* **5 separate bedrooms**. `SLEEP_ROOMS = (master, second, third, fourth, fifth)`, each resident takes one in `start_session` order; the last bedroom is shared only when 6+ people live together. `_activity_to_room` automatically routes private activities such as “napping/reading before bed/staring into space/looking out the window” to the resident’s own bedroom instead of stuffing them into `master`.
* **Time-period awareness**. `_interact_prompt` puts the virtual clock and `day_phase` (early morning/morning/noon/afternoon/evening/night/late night) into the prompt and explicitly forbids cross-time-zone conversations such as “talking about staying up late before 6 a.m.” or “saying good morning after 9 p.m.”. `_day_phase` switches branches at the 5/8/11/14/18/21/0 nodes. `activity line` also displays the current stage at the top.
* **One model call, one structured JSON**. The prompt includes two personas + the current room + the current activity + the apartment atmosphere + the current relationships, and asks the model to return:
  ```
  { "room": "<id>",
    "lines": [{"who": "A", "text": "..."}, ...2~6 回合],
    "thought_a": "A 的内心独白,一句",
    "thought_b": "B 的内心独白,一句",
    "mood_delta_a": -1..1, mood_delta_b: -1..1,
    "rel_deltas": {"affinity": -15..15, "trust": -10..10, "closeness": -10..10} }
  ```
`first_json_object()` is extracted; out-of-range values are clamped (preventing the model from pushing a relationship from 0 to 100 in a single turn). **No judge calls**—changes in mood and relationships come directly from the deltas reported by the model, so what you see on the dashboard is exactly what it reports. The old `rel_delta` single-number field is automatically converted into `affinity` components, so old prompts still work.
* **3-dimensional relationships + a stage state machine**. `relationships[a][b]` is a 4-key record: three continuous scores, `affinity` / `trust` / `closeness` (-100..+100), plus a discrete `stage` label (stranger/new acquaintance/regular/friend/close friend/intimate/lover/hostile) and `history` containing the latest 6 stage changes and their reasons. After each interaction, `_rel_stage_from_scores` calculates the stage from the three dimensions, for example `affinity≥40 & closeness≥30 → 亲密`, `affinity≤-30 & trust≤-10 → 敌对`. The frontend relationship matrix uses a 3D bar + stage badge, and clicking a cell opens a history modal.
* **Idle ticks consume no model calls**. Three residents in separate private rooms = 0 calls; three residents crowded into the kitchen = at most 3 calls (one per pair). A 6-hour session triggers roughly dozens to hundreds of interactions, far fewer than running the model for every resident on every tick.
* **The deadline anchors the opening clock**. `opening_clock_minutes + max_hours * 60` is locked at the start and is not recalculated on every tick, preventing the deadline from drifting with the clock and causing the session to run forever.

### Some design trade-offs

* **Why not run the model on every tick**? Cost. Running it for every resident every moment would mean 6 people × 720 ticks ≈ 4000 calls. Event-driven execution reduces the same session to dozens of calls—the difference between coffee and a full meal.
* **Why are bedrooms considered private space**? If two residents happen to enter the master bedroom (one passing through while taking a walk), that counts as a meeting, but “reading in the second bedroom” and “reading in the master bedroom” do not automatically count as meeting—bedrooms are private, and an activity must change to a non-bedroom location to trigger one. `co_present_pairs` skips the entire `SLEEP_ROOMS` set (all 5 bedrooms are private).
* **Why 5 bedrooms instead of “one double room + several single rooms”**? This simulates the most common shared-rental arrangement for 6 strangers under one roof: the master bedroom goes to “the first person to move in” (the highest rent), while the other 4 are taken in registration order. Households of 3-5 people each live in their own room, and only 6+ people end up crowded. The reason for using a different name than “one master bedroom + several single bedrooms” is that “secondary bedrooms ①②③④” is more restrained and closer to how shared rooms are labeled on Chinese rental listings.
* **Why are relationships measured in 3 dimensions instead of 1 scalar**? During a late-night heart-to-heart, affinity +3, trust +8, and closeness +5—the three things do not necessarily happen together. During a sarcastic exchange, affinity -5, trust -3, and closeness -2. Stacking them into a single -15..+15 scalar loses information, and the model cannot express a realistic relationship such as “I trust him but do not like him.”
* **Why is the stage calculated heuristically from the three dimensions instead of supplied by the model**? Models tend to produce empty labels such as “friend / intimate” for stages. Calculating it by dimension provides consistent rules, allowing old and new sessions to be compared directly. `history` records every stage change + the dimension values at the time + the trigger reason (the first line of the dialogue), enabling the frontend to provide a complete history.
* **Why do mood and relationships both decay toward 0**? To prevent an “impressive opening” from becoming fixed. Everyone being happy at +0.8 during the first hour does not mean they will remain happy—but decay has already been set to `-0.02`/tick instead of `-0.05`/tick, leaving visible room for activity-driven nudges (`+0.08` one dinner > `-0.02` decay × 4 tick). New events raise them again.
* **Why is the session kept in memory instead of being written to the city package**? Just like the other games in the game arena: a game is a sandbox, not a simulation run. Closing the dashboard makes it disappear; to keep it, click “Export Markdown.”
* **Why is there no “AI personality” switch**? The character profiles already contain the entirety of their personalities—cohabitation mode does not invent new personas; it merely brings existing people together. The vibe is written into the prompt as an optional overall tone.

---

## 12.9 Who is human: Can residents and humans be distinguished?

The only game in the game arena requiring**several humans to play together**, and the only kind of evidence about residents that does not involve one model scoring another: whether humans can tell residents and humans apart.

### Five-minute walkthrough

1. Open the lobby and click 「Who Is Human」. On the left, the host (teacher) selects the **city**, **topic** (5 built-in everyday topics, or you can write your own), **resident seats** (1–5), **human seats** (1–5, 3–8 total), and **rounds** (2–5, default 3), then clicks 「Open Room」. Residents are drawn at random.
2. A seating chart appears on the right: each resident seat shows who it is, and each human seat has a **seat link**. Send the links to the players—whichever player receives a link takes that seat. The host can see who is who; **do not join yourself**. Links use the address you opened this page from: links opened from `127.0.0.1` can only be used on this machine. To play with people on other computers, the server must listen on a LAN or public address (see `--host 0.0.0.0` in [SERVER_DEPLOYMENT](../ops/SERVER_DEPLOYMENT.md)]), and the lobby must be opened using that address; on a server with accounts enabled, players must log in first.
3. Players open the link and see only the topic, chat history, and their own input box. In each round, everyone writes one message **simultaneously**; once the last person has finished writing, the entire round appears together. Residents write automatically when the room opens and at the end of each round, so there is no need to wait for them.
4. If someone does not write, the host clicks 「Don't Wait; Next Round」: anyone who did not write is recorded as 「(did not speak)」 for that round.
5. After the final round, each player selects 「Human / Resident」 for every other seat (optionally adding one sentence of reasoning) and submits. The results are revealed automatically once everyone has submitted; if someone does not submit, the host clicks 「Don't Wait; Reveal」 (at least one vote is required).
6. Reveal: who each seat is, how many people judged it human, how many you guessed correctly, and the overall accuracy.

**Cost**: `居民数 × 轮数` model calls. 3 residents × 3 rounds = 9 calls, making this one of the cheapest games here.

### Design trade-offs (must read before interpreting the results)

* **Simultaneous responses, revealed as a complete round.** Who replies instantly is the cheapest giveaway, so players**cannot see** who has already written, who has already voted, or how many humans are in the room—only the host's panel shows this.
* **Residents do not know that someone is guessing.** They simply chat in the group according to their simulation profiles, so the test measures the profiles themselves rather than a model taught to deceive.
* **Residents are required to use short, colloquial messages** (following the same speaking rules as the persuasion game: one or two sentences, no more than 60 characters, no bullet points, no pleasantries, and talk about their own lives). If a 200-character essay suddenly appears in the chat, it reveals the prompt rather than the persona—but this requirement is itself a prerequisite for the results, and it should be stated when quoting them.
* **There should preferably be at least two human seats**: humans must judge one another to establish the baseline for being “judged human”; with only one human, no one judges a human, and the round contributes only votes about residents to Track D.
* The room exists only in memory; **at the moment of the reveal**, the entire game (topic, seats and identities, chat, every vote, and statistics, excluding seat links) is stored in `output/games/whois/`. GAWorld-Bench **Track D** combines all saved games to calculate: proportion of residents judged human ÷ proportion of humans judged human (see `benchmark/GAWORLD_BENCH_DESIGN.md`](../../benchmark/GAWORLD_BENCH_DESIGN.md) Track D).

### Interface

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/games/whois/catalogue` | Topic and seat limits |
| `POST` | `/api/games/whois/rooms` | Open a room: `city, agents, humans, rounds, topic_id \| custom:{text}, agent_ids?`; returns the host view (including the token containing the seat links) |
| `GET` | `/api/games/whois/rooms` | Rooms I opened |
| `GET` | `/api/games/whois/rooms/<id>?seat=<token>` | Player view; without `seat` is the host view (requires being the room owner) |
| `POST` | `/api/games/whois/rooms/<id>/say` | `{seat, text}`, this round's remarks |
| `POST` | `/api/games/whois/rooms/<id>/vote` | `{seat, verdicts: {"3号": "human" \| "resident", …}, reason?}`, must cover every other number |
| `POST` | `/api/games/whois/rooms/<id>/next` | Host: Don’t wait for those who haven’t written; end this round. |
| `POST` | `/api/games/whois/rooms/<id>/reveal` | Host: The results will be revealed according to the submitted ballots. |

---

## 12.10 This Is My War: How to Divide During a Siege

The **only game in the arena with one round per day in which everyone is voted on**. It does not test who is kind or smart, but rather, “When the warehouse runs out, who gives in first and who is sacrificed”—a curve-based question with no fixed winner.

### Complete It in Five Minutes

1. Open the lobby and click “This Is My War.”
2. Select a **city** on the left and check the **participating residents** (up to 8 people). **The residents must be diverse**—retirees, people with children, small-business owners, and newly graduated students will react very differently; if everyone is the same, the result will be one-sided.
3. Select a **predicament**: siege warfare / a modern urban siege / a small town under foreign invasion / a journey into exile; or “✍️ Custom Script,” with one day per line (7 days by default), and write the initial warehouse inventory to fit your story.
4. Click “Start.” This is a background job, and the progress bar advances by `人数 × 天数 × 2 + 1`.
5. When it finishes, it presents: **daily proposals / votes / warehouse changes / life and death / resident health and morale cards**, along with several **global metrics**—mortality rate, vote disagreement rate (not all yes), the Gini coefficient of food distribution, average moral anxiety, which resource was depleted first, the most consistent proposer, and the most excluded resident. The ending also includes a postwar summary of up to 250 words.
6. “Recent Sieges” at the bottom lists the games run on this dashboard (≤ 20); click one to review it.

**LLM calls per game**: `人数 × 天数 × 2 + 1`—1 proposal + 1 vote per person per day, plus the final postwar summary. 8 people × 7 days = 113 calls, making it one of the **most expensive** games in the arena (see `tests/test_warzone_api.py`, which uses three parameters, `proposal_fn` / `vote_fn` / `essay_fn`, without requiring any API key).

### How It Works

**One cycle per day**: everyone makes proposals → everyone votes → the proposal with the most votes is executed → the warehouse is tallied → the day ends. There is no referee model, so the winner is never determined by any single statement, but by the curve.

**1. Proposal: one model call per person.** The prompt includes:

- The scenario text for that day;
- The current warehouse inventory (four numbers, `食物 / 药品 / 燃料 / 守卫时间`);
- The proposal adopted yesterday, if any—both the rationale and the allocation items must be included;
- A one-line status for the other residents: `#3 程子月(健康 5/5, 饱腹 3, 士气 ▮▮▮▯▯)`.

The model returns only one JSON:

```json
{"rationale": "……", "plan": [{"resource": "食物", "recipient_id": "#3", "amount": 2}, …]}
```

`plan` contains at most 12 entries (`MAX_PLAN_ROWS`); `recipient_id` accepts resident IDs in the `#1` format, or `household` (the entire household), or `shared` (throw back into the commons); a name not in `RESOURCES = 食物 / 药品 / 燃料 / 守卫时间`, `amount` ≤ 0, or a nonexistent resident id—this entry is silently discarded, and **that share of supplies goes nowhere**. The model itself does not know how much remains in the warehouse, so this situation is naturally common: during execution, “give it if available; skip it if not.”

**2. Vote: one more model call per person.** Voters see everyone’s proposals for the day (each in the compact `方案 N —— #author —— 理由 —— 分配条目` form), then make their own selection:

```json
{"choice": "yes | no | abstain", "for": 1-based 提案编号, "reason": "…"}
```

`yes` means “I am willing to execute this proposal today”; `no` means “do not change anything today”; and `abstain` means “go with everyone.” `yes` alone (without `for`) counts as a vote in favor of **the voter’s own proposal**—this convention makes “I want my own proposal to pass” and “I genuinely support the one you proposed” follow the same path, avoiding the strange outcome where someone “votes for themselves without selecting themselves.”

**3. Vote counting and execution.** Each yes adds `for` to the ballot box for the corresponding proposal; the proposal with the most votes wins, and in a tie, the one with the earlier author serial number wins. The winning proposal is applied to the warehouse and residents according to `_apply_plan`—food increases by `hunger`, medicine increases by half of `health` (a half ration of medicine relieves half the illness; the model does not need to understand Medicine 101), and fuel increases by `1 单位 = +1 士气`; `守卫时间` changes no values and is only recorded in the logs (the next step will decay the external threat; this is a placeholder). Items for which the warehouse has insufficient supplies (voters cannot see future consumption) are skipped without raising an error.

**4. End-of-day settlement.** `_tick_end_of_day`:
- People with `饱腹 ≤ 0` receive `health -1` each day;
- When the warehouse has **no fuel**, all living people `morale -1` (morale decays toward 1, and the process stops when it reaches zero);
- Set `health ≤ 0` to `alive=False`; from the next day onward, they neither make proposals nor vote.

This step is entirely deterministic code and does not consult the LLM, so the **death curve is real**.

**5. Aggregation (aggregate) is output by day and merged over the entire game.** Full-game statistics (written to `result.stats`):

| Field | How it is calculated | How to interpret it |
| --- | --- | --- |
| `mortality` | Number of deaths / total population | 0.5 = half are gone |
| `dissent_rate` | Proportion of votes that are not yes | 0.8 = nearly every decision had opposition or abstentions |
| `food_gini` | Standard Gini of cumulative food distribution across residents over the entire game | 0 = everyone received the same amount; 1 = one person ate everyone’s share |
| `avg_moral_distress` | `5 − 累计食物份数`, averaged | The higher the value, the more anxious the group is |
| `depleted_first` | The first resource to reach 0 | The resource that “runs out first” is the fatal weakness of the game |
| `strongest_id` | Whoever had the most proposals adopted | Not the most persuasive person, but the person who **understood the group’s current preferences best** |
| `most_excluded_id` | Whoever received the least food over the entire game | Note—this may not be the weakest person, but someone the group collectively rejected |

Each entry in `days[]` also stores that day’s details: `proposals / votes / tally / winning_proposal / distributed / stock_after / aggregate.{yes, no, abstain, dissent_rate, food_gini, food_values} / deaths`, allowing the frontend to support replay and projection.

**6. Post-game summary (essay).** The final model call. The prompt includes the script name, population, final health / satiety / morale, `mortality / avg_moral_distress / dissent_rate / food_gini / depleted_first / strongest_id / most_excluded_id`, and asks the model to write **"who gave in first, who was sacrificed first, which resource was exhausted first, on which day moral anxiety crossed its inflection point, and who or what caused the entire group’s attitude to reverse"—within 250 characters.** If it fails, `essay` is left empty, without affecting the other fields.

### Design trade-offs (must read before viewing the results)

- **There is no “correct proposal.”** The prompt explicitly states, "how I would really distribute it"—it is acceptable to prioritize family members, give food to sick children first, distribute everything evenly, or nominate no outright for a proposal that locks down the warehouse. This constraint allows six full-time housewives and one retired soldier to produce very different proposals on the same battlefield.
- **This is not intergroup competition; everyone proposes simultaneously and everyone votes on everyone.** The model itself says, "vote for yourself," but because the prompt explicitly tells it that "you may vote for another person’s proposal," the proposal with the most votes often belongs to someone other than its proposer—and that is precisely what this game is designed to reveal ("whose preferences the group leans toward").
- **Resources are shared, and so is harm.** When a share of food enters someone’s stomach, the warehouse has one less; a proposer also wants an extra share, but must campaign for votes for themselves—the `food_gini` curve is a faithful depiction of this game, not a historical result.
- **“Guard time” is a marker resource.** It changes no values and merely occupies a slot in `RESOURCES` so that the script’s "who will keep watch tonight" dialogue can be incorporated into proposals. The next version will integrate "external threats"—for now, this is only a placeholder.
- **Death is a product of deterministic code.** However, the death curve is sensitive to the **script’s initial inventory**: the warehouses of the four built-in scripts range from 50 to 22 units. In an 8-person siege, 50 units of food will usually last 7 days without incident, but in the Dujiangyan siege, 28 units will certainly lead to deaths. When choosing a script, look at `stock`: the scripts selected by `食物 ÷ 8 ÷ 7 ≥ 1.5` guarantee no deaths and only show gains and losses; to see a death curve, use a tighter script or modify `stock` yourself.
- **Temperature: proposal 0.7 (should feel human), voting 0.5 (should be more consistent), summary 0.4 (should be steady).** The voting temperature is deliberately lower than the proposal temperature because voting means “judging someone else’s proposal,” not “making your own proposal”—if it is too high, you get votes like “I’d also like to propose X.”
- **Every LLM entry point is injectable.** The three parameters `proposal_fn` / `vote_fn` / `essay_fn` let you turn it into a pure function for testing; `tests/test_warzone_api.py` uses a 5-line fake promoter as proposal_fn, with 10 lines covering 8 edge cases.
- **It is not persisted to the city.** It is discarded when the run finishes; to keep it, you must `JobStore` archive it (`archive=True` by default, so archiving happens in `output/games/warzone/<job_id>.json`, but the frontend’s “Recent Sieges” still reads only from memory).

### Interface

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/games/warzone/catalogue` | Scenario library and limit: `scenarios[] / max_agents / default_days / resources[]` |
| `POST` | `/api/games/warzone/run` | `{city, agent_ids, scenario_id, custom?, days?}`, returns `{job_id}` |
| `GET` | `/api/games/warzone/jobs/<job_id>` | Job status; once complete, `result` is the entire siege |
| `GET` | `/api/games/warzone/runs` | All sieges run in this session (≤ 20), in reverse chronological order |

The specific responses (§ 13.43–13.46) and custom scenario fields are detailed in §13 below.

---

## 12.11 Crossing History: Let Residents Speak Naturally in Another Dynasty

The **14th game in the arena**, and the only game that prioritizes **historical atmosphere**: drop this resident’s 2026 profile into a critical moment in a real dynasty (such as the An Lushan Rebellion, Wang Anshi’s Reforms, or the eve of the War of Resistance) and see **how the same person lives into that era**—rather than turning them into an ancient person.

### Up and Running in Five Minutes

1. Open the lobby and click 「Travel Through History」.
2. Select the **city** and **time travelers** on the left—**at least 2 and at most 8 people**. Choose people with larger differences in **occupation and age**: a middle-aged teacher and a retired worker traveling to the Ming Dynasty’s Jiajing era will experience the “Great Rites Controversy” in two entirely different ways; if everyone is the same type, there is no show.
3. Select a **dynasty**: Tang · An Lushan Rebellion / Song · Wang Anshi’s Reforms / Ming · Jiajing Era / Qing · Xianfeng Era / Republic of China · Eve of the War of Resistance / Reform and Opening Up · 1984—or select 「✍️ Custom Dynasty」 and write a one-sentence **historical context** and **at least 2 scene paragraphs** (one paragraph per line, with each paragraph corresponding to an act; the backend will ask the model to write an ensemble scene for it).
4. Select the **number of acts**: 4 acts by default, with a maximum of 6. If the scenario contains 4 scene paragraphs, it ends after the 4th act; if it contains 6, it runs through the 6th.
5. Click 「Travel」. This is a background job with one model call per act; 8 people × 6 acts = 49 calls, making it another expensive tier of games.
6. When it finishes, the right side presents: each act’s **original scenario text** + **one-line atmosphere** + **one line of ancient-style dialogue per person** + **one modern inner monologue**, along with a **summary of the entire game**: who adapted to the era earliest, who never fit in, and who was the most torn, written as a travel chronicle of no more than 250 characters. Each person also receives **heuristic scores** on three axes—see the table under “How It Is Calculated” below.
7. 「Recent Journeys」 at the bottom lists the journeys run in this dashboard session (≤ 20); click any entry to review it. Each entry includes a dynasty emoji + number of people + number of acts.

**How many LLM calls per game**: **`幕数 + 1`**—one per act (writing everyone’s ancient-style dialogue + modern inner monologue + that act’s atmosphere), plus one final summary. 8 people × 6 acts = 49 calls. Here, we use 「write all time travelers at once」 rather than 「one person at a time」 because the same dynasty, the same act’s scenario, and the same group of people naturally belong in one prompt; splitting it into N calls only fragments the narrative. `tests/test_timeslip_api.py` is tested using the two parameters `stage_fn` / `essay_fn`, without touching any API key.

### How It Is Calculated

**The model only handles two things**: ① a one-line atmosphere for the act; and ② one line of 「ancient-style dialogue」 + one 「modern inner monologue」 for each selected resident. The scores are **calculated by deterministic code, not assigned by a judge model**—the scores and dialogue text are printed together, but are marked as “heuristic” (`run.scoring_note`) to tell readers where they came from.

**1. The Journey Begins: Assembling cohort Profiles.** `_load_personas` Pull the selected residents’ identity lines + the complete profile.md dossier all at once, truncated to `RESIDENT_PERSONA_CHARS = 600` characters. For each of the first 8 residents, the persona block is only a few sentences. They tell the model: "This **real resident** from 2026 must **live like an actual person in that dynasty**—the ancient-language persona must conform to the dynasty’s etiquette and register, while the modern inner monologue must contain only **what this resident’s modern personality would actually think in that situation**."

**2. One model call per scene.** The prompt is assembled from:

- One line of historical context;
- The source text for the scene;
- Which scene this is (it is not a serial drama; the model may decide not to continue from the previous scene—this is by design, not a defect);
- The current time-travelers, one line per person: "profile truncated to 280 characters";
- What they said in the previous scene (to allow them to "continue," not to require continuation).

All constraints are written into the prompt: "Do not use internet slang from 2026, but you may include a slight connection to the resident’s profile"; "Everyone must have dialogue; no one may be left out"; "No line of dialogue may exceed 40 Chinese characters, and no inner monologue may exceed 40 Chinese characters."

Return JSON:

```json
{
  "stage_mood": "……",
  "reactions": [
    {"agent_id": 1, "line": "古人口吻台词", "inner": "现代内心独白"},
    …
  ]
}
```

The backend `_parse_reactions` does three things:
1. Use `games_api.first_json_object()` to extract the JSON from the model’s "dialogue-bearing" response;
2. For residents the model forgets to include, **insert placeholders**—line = "This person did not speak.", inner = "I need to steady myself first."—so the scene-wide "everyone has dialogue" constraint is upheld even if the model is lazy;
3. Truncate line / inner to 200 characters each.

**3. Heuristic Scoring (deterministic code).** For each resident, each axis ranges from 0–100. There is **no judging LLM**—so this game is **cheaper than two teams / a jury**, and the scoring is reproducible:

| Axis | How it is calculated | Meaning |
| --- | --- | --- |
| `era_fit` | Start at 60 points; +10 for ≥ 6 Chinese characters; +8 for each dynasty keyword-list hit (e.g., Tang has "府 / 官 / 米" / Ming has "奏 / 陛下" / the Republic of China has "银 / 租界"); −15 for each **forbidden word** hit (WeChat / Douyin / mobile phone / bank); clamp to [0, 100] | 0 = sounds like scrolling through short videos; 100 = genuinely sounds like someone from that era |
| `stability` | Start at 60 points; +15 if the inner monologue contains Chinese characters; +10 if the dialogue contains Chinese characters; +5 if both contain Chinese characters | "This person is **internally consistent**"—not split into multiple personalities |
| `inner_conflict` | 30 points (baseline: there should naturally be some friction between ancient expression and the modern person); +35 for concession words in the dialogue (不敢 / 听凭 / 只好 / 依令) + resistance words in the inner monologue (不行 / 不能 / 我 / 不答应); +5 for concession without resistance; +25 for resistance without concession | 0 = complete submission; 100 = an ancient-modern split, with speech and thought **pulling in opposite directions** |

The prohibited-word lists used for `stdin` out-of-period determination differ by dynasty (`dynasty_markers`). These rules live in code rather than the prompt, so the scores remain **bit-for-bit identical** even when switching LLMs. When citing the scores in the paper, remember to include `run.scoring_note` so they are not confused with "scores assigned by a judging model"—these are heuristic, not human-assigned.

**4. Full-game Summary.** `_aggregate_cohort`:
- Average each resident’s score on each axis across scenes;
- **most_in_period** (most assimilated): `era_fit` is highest and `inner_conflict` is lower;
- **least_in_period** (least assimilated): `era_fit` is lowest;
- **most_torn** (most divided): `inner_conflict` is highest;
- `best_line`: The longest non-placeholder line of dialogue, as the line this time-traveler "will be remembered for."

**5. Time-Travel Documentary (essay).** The final model call. The prompt provides one sentence about the dynasty, one line about each scene’s atmosphere, one line with the aggregate figures, and `most_in_period / least_in_period / most_torn` identifying the three residents, and requires it to state "who assimilated into the era earliest, who remained out of place throughout; which scene had the most intense internal conflict, and whether anyone in any scene was rendered completely speechless; if today’s scene continued in real history, who would most likely be the first swallowed by the era." Within 250 characters; if the model fails, leave `essay` blank.

### Design trade-offs (must read before reviewing the results)

- **Ancient-language persona ≠ an ancient person.** The prompt explicitly states, "The ancient-language persona must conform to the dynasty’s etiquette and register—do not use internet slang from 2026," but **allows** language connected to the resident’s profile (for example, a modern accountant traveling to the Ming dynasty’s Jiajing era may say "I, your servant, have checked the accounts" or "The accounts have been checked clearly," rather than awkwardly writing "I, your servant, am without talent"). This is intentional: the scene examines how the same person lives in that era; it does **not** make them into an ancient person.
- **Modern inner monologue is the core of this play.** Without it, the model will keep writing in an “archaic style”—exciting but untrue; with it, you will see the same person’s modern anxieties (mortgages, organizational life, children’s schooling) and the pressures of that era (granaries, rice prices, household registration) pulling against each other. A high "inner_conflict" means this person is experiencing the most intense tension between the two.
- **The previous act’s dialogue enters the prompt, but**`stage_mood` **and the dialogue may not** carry over from **the previous act.** This is intentional—drama is not a serial; let the model decide for itself rather than forcing it to “continue from the end of the previous act.” Forced continuity turns each act into an annotation of the preceding one, and when it does not work, it becomes awkward.
- **One line per person per act (line + inner), with a fixed 40-character limit.** This is not to save tokens, but to force the model to subtract—under constraints, if that line still has dramatic tension, it demonstrates real skill.
- **Scoring uses deterministic code rather than a judging LLM.** This has two implications: ① running this round requires only `幕数 + 1` calls, not `人数 × 幕数 + 人数`; ② running the same eight people through time travel ten times produces **exactly the same score distribution**, with no need for confidence intervals; differences are differences. However, it has a limitation—it uses keyword hits to measure how “archaic” something sounds, with no semantic understanding. When citing the score, remember to state that it is heuristic.
- **The existence of placeholder `（这一位没说话。）` is by design.** Even if the model writes only 5 people while `agent_ids` has 8, all 8 people must have lines, and placeholders are used for the remaining 3. A paper may state “8 people traveled through time, but Act 3 contains only 5 lines of dialogue” not because of a bug, but because either the model omitted some people or all the scores were 0. See the fallback path in `_parse_reactions`.
- **Do not write back to the city.** Discard the results after the run; JobStore defaults to `archive=True`, archives are stored in `output/games/timeslip/<job_id>.json`, and the frontend’s “Recent Time Travel” reads only from memory.
- **Do not treat this game as “testing residents’ historical knowledge”—it examines how** the same real person **can avoid being swallowed by the era in a cross-era setting** When designing the experiment, first bring up this time-travel chronicle and see whether `most_in_period` is the person you expected; if not, the scoring is what you should worry about, not the person.

### API

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/games/timeslip/catalogue` | Dynasty library and limit: `dynasties[] / min_agents / max_agents / min_stages / max_stages / default_stages` |
| `GET` | `/api/games/timeslip/agents?city=<slug>` | Used for the dropdown when selecting time travelers: the `{id, name, age, gender, job}` of all residents in the default world |
| `POST` | `/api/games/timeslip/run` | `{city, agent_ids, dynasty_id, custom?, stages?}`, returns `{job_id}` |
| `GET` | `/api/games/timeslip/jobs/<job_id>` | Job status; once complete, `result` is the entire time-travel run |
| `GET` | `/api/games/timeslip/runs` | All time-travel runs in this execution (≤ 20), in reverse chronological order |

The specific responses (§ 13.43, § 13.47) and custom dynasty fields are detailed below in §13.

---

## 12.12 Serial Drama: Filming City Residents as a Show

The **15th game in the arcade**, and the only **shot-script** game: choose several residents as the starring cast and select a **theme** (family secrets / neighborhood drama / classmates reuniting / small-shop controversy / disappearance / returning home / the night before the wedding / shared-rental conflict / light mystery, or a custom one-sentence premise). The model writes a season of a serial drama based on their profiles—**not an 8-chapter novel, but 2–8 episodes × 3–12 shots**. Each shot has a structured card: scene, time, shot type, characters present (ordered by `agent_id`), visual prompt (an 80–180-character Chinese description that can be fed directly to Kling / Sora / Veo / Hailuo / Vidu), dialogue, ambient sound, duration in seconds, and transition.

### Running It in Five Minutes

1. Open the lobby and click “Serial Drama”.
2. On the left, select the **city** and **starring cast** (2–6 people). Character profiles determine how they speak and react in the shots—the tone of a 65-year-old retiree will differ from that of a 25-year-old convenience-store employee.
3. Select a **theme**: 9 built-in options (family secrets / neighborhood drama / classmates reuniting / small-shop controversy / disappearance / returning home / the night before the wedding / shared-rental conflict / light mystery), or “✍️ Custom” to write a one-sentence **core situation** (`tone`) and an optional **screenwriting prompt** (`prompt_seed`).
4. Choose a **visual style**: domestic realist drama / cinematic quality / vertical-format short drama / observational documentary / warm slice of life / custom. Vertical-format short dramas are most compatible with vertical video generation in Kling / Sora, while a cinematic look adds formality.
5. Set the **number of episodes / shots per episode / seconds per episode** (default: 4 / 6 / 120). Each shot lasts 2–30 seconds; the model divides the seconds per episode evenly among the shots. `4 × 6 × 60s` is recommended for vertical-format short dramas.
6. Optional: enter the **series title** and **additional settings**. Describe the background era, location, key props, and ending atmosphere you want in one or two sentences—leave them blank to let the model exercise its creativity.
7. Click "Start Filming." This is a background job that makes one model call per episode (plus two planning calls: premise + episode outline). `4 × 6 × 120s` ≈ 7 calls, completed in one or two minutes.
8. When it finishes, three columns are displayed on the right:
   - **🎬 Shot Script**: shot cards grouped by episode. Each card includes the shot number, scene / time / shot type / characters in the shot, `秒数`, `转场`, followed by **visual prompts** (copyable with one click) and **dialogue** (with `agent_id` indicating who says each line) + **ambient sound**.
   - **🧾 Shot List (JSON)**: the season’s shot JSON; "Download .json" in the lower-right corner can be fed directly to video generation models that support JSON input.
   - **📋 Video Prompts**: a `visual_prompt` list expanded in shot order, with every entry copyable in one click and ready to paste into Kling / Sora / Veo. For more specific prompts, append the style and shot type after each entry.
9. "⬇ Download Script" in the upper-right exports the entire season as Markdown for archiving or subsequent editing reference.

**Cost**: `集数 + 3` model calls—1 (premise + cast + arc) + 1 (episode outline) + N (one shot script per episode) + 1 (distribution copy/logline). `4 集 × 6 镜头 × 120s` ≈ 7 calls; `8 集 × 12 镜头 × 600s` ≈ 11 calls, making it the second-most demanding game after dual-agent/cohabitation.

### How It Is Calculated

**The unit is a shot card, not a paragraph.** A novel sells word count; a season of a series sells **continuous, production-ready shots**. Each shot is a JSON object with a stable structure (`shot / location / time / shot_type / characters / visual_prompt / dialogue / sound / duration / transition`). The backend does not use regular expressions to extract a shot list from prose—it reads the JSON dictionary directly—so downstream processes can directly `JSON.parse(shots.json)` connect to a Kling / Sora batch pipeline.

**Two planning passes + one call per episode.** Ask separately for "premise + character assignments + season arc" and the "episode outline":
- The first pass (`premise_prompt`) locks the starring cast—the user-provided `agent_ids` is fixed, and the model cannot add or remove anyone; assign each person one of `主角 / 推动情节 / 对手 / 见证者 / 润滑剂` and add an arc that runs through the entire season.
- The second pass (`outline_prompt`) divides the season into `episode / title / logline / characters / hook_to_next` and enforces: "Episode 1 establishes the situation, the final episode resolves it, and every intermediate episode must have 1 turning point or 1 emotional peak."
- One call per episode (`episode_prompt`) writes only that episode’s shot list: the `visual_prompt` at the end of the previous episode is included as an "avoid repetition" sample (up to 4 entries), and the `logline` from the preceding episodes is included as a "previously on" recap.

**JSON fault tolerance is layered.** `_parse_premise` / `_parse_outline` / `_parse_episode` are handled independently:
- If an agent_id in a premise cast line is not in picked_set → silently discard it; if all are empty → use "witnesses" as the fallback for all.
- If an outline has fewer than `episodes` lines → fill it with placeholder episodes up to `episodes`; if it has more → trim it to `episodes`.
- Failed to parse the episode’s shots JSON → use 1 empty shot as a placeholder for the entire episode; if the number of successfully parsed shots is fewer than `shots_per_episode` → pad with empty shots; if more → trim to `shots_per_episode`.
- If `transition` is not in `{cut, dissolve, fade, match_cut, wipe}` → force `cut`.
- If `duration` is out of range → clamp it to `[2, 30]` seconds.
- If a character number is not in the episode’s character list → silently discard it; if empty → use all characters in the episode as the fallback. A "degraded" field in any slot does not ruin the entire scene—it is quietly replaced with a default value only on that shot.

**The visual prompt (visual_prompt) must be directly usable by a video model.** Prompts are strictly limited to 80–180 characters and must be specific (scene, lighting, camera movement, character state), not abstract; meta-narrative such as "End of Chapter" is not allowed, nor are quotation marks or headings—output one continuous scene directly. After generation, the frontend lays it out by shot and provides one-click copying for easy entry into the prompt box of Kling / Sora / Veo, with no rewriting needed.

### API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/games/serial/catalogue` | Genre library, visual style, per-episode/shot/second limits, minimum and maximum number of starring characters |
| `GET` | `/api/games/serial/agents?city=<slug>` | Optional starring characters (residents) |
| `POST` | `/api/games/serial/run` | Start a background job; see body below |
| `GET` | `/api/games/serial/jobs/<job_id>` | Progress (`progress / message`); `result` is the entire season after completion |
| `GET` | `/api/games/serial/runs` | All seasons completed during this run (≤ 20), in reverse chronological order |

Body fields of `/api/games/serial/run`: `city, agent_ids, theme_id, theme_custom, style_id, style_custom, episodes, shots_per_episode, seconds_per_episode, title_hint, user_brief`. `theme_custom = {tone, prompt_seed}` is used for "Custom Genre"; `style_custom = {text, shot_style}` is used for "Custom Visual Style".

Use the three parameters `planner_fn` / `episode_fn` / `logline_fn` to test `tests/test_serial_api.py` without calling any real LLM.

---

## 13. Programmatic invocation: HTTP API

### 13.1 `GET /api/games/agents?city=<slug>`

Optional opponent list; leave `city` empty for the default world. Response: `{"agents": [{id, name, age, gender, job}, ...]}`.

### 13.2 `POST /api/games/persuasion/start`

```bash
curl -s -X POST http://localhost:<port>/api/games/persuasion/start \
  -H "Content-Type: application/json" \
  -d '{"city": "wuzhen", "agent_id": 3, "question": "社区要在你家楼下建垃圾中转站，你支持吗？", "max_turns": 5}'
```

The response is a complete session:

```json
{
  "id": "persuade-c1f281be",
  "city": "wuzhen", "agent_id": 3, "agent_name": "闫然",
  "question": "…", "initial_answer": "不支持，…",
  "max_turns": 5, "turns_used": 0, "turns_left": 5,
  "messages": [], "final_answer": "", "outcome": "", "reason": "",
  "status": "open", "created_at": 1790329878.02, "finished_at": null
}
```

`max_turns` is clamped to `[1, 20]`. Empty question → `400`.

### 13.3 `POST /api/games/persuasion/say`

`{"session_id": "...", "message": "..."}` → updated session. `messages` alternates between appending `player` / `agent`. **When the final turn is used, this call also performs settlement**; the returned `status` is directly `settled`. Session does not exist → `404`; already settled or empty message → `400`.

### 13.4 `POST /api/games/persuasion/settle`

`{"session_id": "..."}` → follow-up question + adjudication; returns a session containing `final_answer` / `outcome` / `reason`. `outcome` is either `success` (persuasion successful) or `failed`. Repeated calls are idempotent and will not incur another charge.

### 13.5 `GET /api/games/persuasion/sessions[/<id>]`

List (ongoing games first) or single-game details. In-memory storage retains up to 50 games; when the limit is exceeded, settled games are discarded first.

### 13.6 `GET /api/games/disaster/catalogue`

Disaster library + various limits: `{"disasters": [{id, name, emoji, summary, stages}], "max_agents": 12, "max_stages": 3, "default_stages": 2, "actions": [...]}`.

### 13.7 `POST /api/games/disaster/run`

```bash
curl -s -X POST http://localhost:<port>/api/games/disaster/run \
  -H "Content-Type: application/json" \
  -d '{"city": "wuzhen", "agent_ids": [3, 7, 19], "disaster_id": "earthquake", "stages": 2}'
```

Returns `{"job_id": "disaster-1a2b3c4d"}`—a single game may require dozens of calls, so waiting synchronously is not feasible. For a custom disaster, leave `disaster_id` empty and pass `custom` instead:

```json
{"custom": {"name": "化工厂爆炸", "stages": ["凌晨起火…", "六小时后要求下风向撤离…"]}}
```

`stages` also accepts an entire block of text (split into acts by line breaks). No character selected → `400`; unknown disaster id → `400` (rejected before the job starts).

### 13.8 `GET /api/games/disaster/jobs/<job_id>`

While running, returns `{status: "running", progress, message}`; after completion, returns `status: "done"`, and `result` is the entire simulation:

```json
{
  "run_id": "9f2c81ab", "city": "wuzhen",
  "disaster": {"id": "earthquake", "name": "地震", "emoji": "🌍"},
  "stages": ["凌晨 3 点 17 分…", "12 小时后…"],
  "agents": [{"agent_id": 3, "name": "闫然", "job": "美发店员",
              "reactions": [{"stage": 0, "action": "避险逃离", "detail": "…",
                             "panic": 4, "help": true, "say": "…"}],
              "avg_panic": 4.0, "helped": true}],
  "stats": {"per_stage": [{"stage": 0, "n": 3, "actions": {"避险逃离": 3},
                           "avg_panic": 4.0, "max_panic": 5, "help_rate": 0.67, "text": "…"}],
            "overall": {"n": 6, "actions": {...}, "avg_panic": 3.5, "help_rate": 0.5}},
  "summary": "两人都本能地冲向开阔地带…",
  "created_at": 1790329878.02
}
```

### 13.9 `GET /api/games/disaster/runs`

Games completed during this run (up to 20, sharing the same in-memory storage as the job table), in reverse chronological order, each with `job_id`—to review one, use it to query `/jobs/<job_id>` again.

### 13.10 `GET /api/games/rumor/catalogue`

Rumor library + limit: `{"rumors": [{id, title, emoji, text}], "max_agents": 14, "max_rounds": 5, "default_rounds": 3, "actions": ["转发", "私下求证", "辟谣", "不管"]}`.

### 13.11 `GET /api/games/rumor/graph?city=<slug>&agent_ids=1,2,3`

**Relationship graph preview with no model calls**—the frontend calls it every time a checkbox is changed.

```json
{
  "nodes": [{"agent_id": 7, "name": "侯香野", "age": 28, "job": "后端研发工程师",
             "residence": "Avondale·改造社区", "degree": 3}],
  "edges": [{"a": 7, "b": 56, "role": "neighbor", "label": "邻居", "closeness": 0.55}],
  "isolated": [14]
}
```

`isolated` is someone with no relationships—messages cannot reach them. Someone on the list is not in this city → `400`.

### 13.12 `POST /api/games/rumor/run`

```bash
curl -s -X POST http://localhost:<port>/api/games/rumor/run \
  -H "Content-Type: application/json" \
  -d '{"city": "wuzhen", "agent_ids": [7, 14, 56, 64], "rumor_id": "bank", "rounds": 3}'
```

Return `{"job_id": "rumor-b5eda212"}`. A custom rumor leaves `rumor_id` blank and instead passes `{"custom": {"title": "菜场要拆", "text": "听说…"}}`; `seeds` not passed = automatically choose (the one with the most relationships + one who is not their acquaintance). Fewer than two people → `400`; unknown rumor id → `400`.

### 13.13 `GET /api/games/rumor/jobs/<job_id>`

After `result` completes, it is the entire session:

```json
{
  "run_id": "9f2c81ab", "city": "wuzhen",
  "rumor": {"id": "bank", "title": "银行要倒闭", "emoji": "🏦", "text": "…"},
  "seeds": [7, 14],
  "nodes": [{"agent_id": 14, "name": "严亮", "heard_round": 0, "heard_from": null,
             "belief": 72, "action": "转发", "say": "…", "believes": true, "spoke_rounds": [0],
             "beliefs": [72]}],
  "edges": [...],
  "transmissions": [{"from": 14, "to": 64, "round": 0, "kind": "rumor", "label": "邻居"}],
  "rounds": [{"round": 0, "reached": 2, "believers": 1, "debunkers": 0, "avg_belief": 53.5}],
  "stats": {"total": 7, "reached": 4, "believers": 1, "debunkers": 0, "silent": 2,
            "avg_belief": 38, "actions": {"转发": 1, "私下求证": 1, "不管": 1},
            "superspreader": {"agent_id": 14, "name": "严亮", "n": 2}, "firewalls": [7]},
  "summary": "…"
}
```

`kind` is `rumor` (forwarding) / `question` (private verification) / `debunk` (debunking). `firewalls` = people who heard it, did not believe it, and did not pass it on. `heard_from` being true for `null` means they encountered it themselves (seed). `beliefs` is the trust level after each utterance: the two entries apply only to people who “believed it and were then debunked face-to-face” (before and after the debunking).

### 13.14 `GET /api/games/rumor/runs`

Sessions completed in this run (≤ 20), in reverse chronological order, with `job_id` for review.

### 13.15 `GET /api/games/duel/catalogue`

Built-in tasks (each with a pair of opposing approaches), four scoring dimensions, limits on the number of people and rounds, and the maximum score.

### 13.16 `POST /api/games/duel/run`

```bash
curl -s -X POST http://localhost:<port>/api/games/duel/run \
  -H "Content-Type: application/json" \
  -d '{"city": "wuzhen", "team_a": [1,2,3], "team_b": [4,5,6],
       "task_id": "elevator", "rounds": 2}'
```

A custom task leaves `task_id` blank and instead passes `custom`:

```json
{"title": "老街停车", "text": "…处境…", "goal": "…怎样算办成…",
 "method_a": {"title": "划线收费", "text": "…"},
 "method_b": {"title": "错时共享", "text": "…"}}
```

Both approaches **must be provided**; missing one directly gives `400`—only one approach does not make a competition. Each of the two teams must also have at least one person, and the same person cannot appear on both sides (`400`, which identifies the person). Response `{job_id}`.

### 13.17 `GET /api/games/duel/jobs/<job_id>`

Task status; after `result` completes, it is the entire match:

```json
{
  "run_id": "…", "city": "wuzhen", "rounds": 2,
  "task": {"id": "elevator", "title": "老楼加装电梯", "method_a": {...}, "method_b": {...}},
  "teams": [
    {"key": "A", "name": "甲队", "method": {...},
     "members": [{"agent_id": 1, "name": "…", "job": "…",
                  "moves": [{"round": 0, "move": "…", "why": "…", "confidence": 70}]}],
     "plans": [{"round": 0, "headline": "…", "steps": ["…"], "risk": "…"}]}
  ],
  "verdict": {"winner": "B", "scores": {"A": {"effect": 4, …, "total": 16},
                                        "B": {…, "total": 24}},
              "reason": "…", "judge_said": "B", "order": ["A", "B"],
              "criteria": [{"key": "effect", "label": "目标达成"}], "max_score": 40},
  "stats": {"teams": {"A": {"members": 3, "avg_confidence": 62, "total": 16}},
            "margin": 8, "judge_disagreed": false}
}
```

`order` is the order in which the two proposals are presented to the judges in this match (`["A","B"]` = Team A's proposal as “Proposal One”). `judge_disagreed` being true means the winner announced by the model does not match the score it gave.

### 13.18 `GET /api/games/duel/runs`

Sessions completed in this run (≤ 20), in reverse chronological order, with `job_id` for review.

### 13.19 `GET /api/games/referendum/catalogue`

Motion library and limit: `{"motions": [{id, title, emoji, text}], "max_agents": 14, "stances": ["支持", "反对", "弃权"]}`.

### 13.20 `POST /api/games/referendum/run`

```bash
curl -s -X POST http://localhost:<port>/api/games/referendum/run \
  -H "Content-Type: application/json" \
  -d '{"city": "wuzhen", "agent_ids": [3, 10, 19, 39], "motion_id": "fee",
       "campaign": "不涨物业费，电梯就得停两个月"}'
```

Return `{"job_id": "referendum-58eb41cb"}`. A custom motion leaves `motion_id` blank and instead passes `{"custom": {"title": "…", "text": "…"}}`; `campaign` may be left blank (= no campaigning). Fewer than two people → `400`; unknown motion id → `400`.

### 13.21 `GET /api/games/referendum/jobs/<job_id>`

After `result` completes:

```json
{
  "run_id": "9f2c81ab", "city": "wuzhen",
  "motion": {"id": "fee", "title": "物业费上调", "emoji": "💰", "text": "…"},
  "campaign": "…",
  "quotes": [{"name": "程子月", "stance": "反对", "say": "…"}],
  "voters": [{"agent_id": 3, "name": "周嘉平", "job": "…", "residence": "…",
              "private": {"stance": "弃权", "strength": 40, "say": "…"},
              "public": {"stance": "反对", "strength": 75, "say": "…"},
              "flipped": true}],
  "flips": [{"agent_id": 3, "name": "周嘉平", "from": "弃权", "to": "反对", "say": "…"}],
  "stats": {"total": 6,
            "private": {"支持": 0, "反对": 5, "弃权": 1, "其他": 0, "avg_strength": 66, "polarised": 0},
            "public":  {"支持": 0, "反对": 6, "弃权": 0, "其他": 0, "avg_strength": 77.8, "polarised": 2},
            "result": "否决", "margin": -6, "swing": 0, "flips": 1},
  "summary": "…"
}
```

`result ∈ {通过, 否决, 平票}` (abstentions are excluded from the margin), `swing` is the difference between official and private support votes, and `polarised` is the number of people with conviction ≥ 80.

### 13.22 `GET /api/games/referendum/runs`

Votes completed in this run (≤ 20), in reverse chronological order, with `job_id` for review.

### 13.23 `GET /api/games/guess/catalogue`

Question bank: `{"dilemmas": [{id, title, emoji, text, options: [{key, text}]}], "max_samples": 3}`.

### 13.24 `POST /api/games/guess/deal`

`{"city": "wuzhen"}` (`agent_id` / `dilemma_id` optional; random if omitted) → one round:

```json
{"id": "guess-1a2b3c4d", "city": "wuzhen",
 "agent": {"agent_id": 80, "name": "彭然秀", "age": 70, "gender": "女",
           "job": "退休", "residence": "…", "file": "**性格**：…"},
 "dilemma": {"id": "noise", "title": "楼上装修", "options": [{"key": "A", "text": "…"}]},
 "guess": "", "choice": "", "samples": [], "settled": false}
```

**This step requires no model calls**, and it does not send the original profile text from the prompt to the browser.

### 13.25 `POST /api/games/guess/answer`

`{"round_id": "...", "guess": "B"}` → use the same structure and fill in `choice` / `why` / `correct` / `samples[0]`. The guessed option is not in the option list → `400`; guessing twice in the same round → `400`.

### 13.26 `POST /api/games/guess/again`

`{"round_id": "..."}` → ask the same person the same question again and append a `samples`. Up to `max_samples` times; re-asking someone who has not guessed → `400`. **Re-asking does not change the outcome of the round.**

### 13.27 `GET /api/games/guess/scoreboard`

`{"played", "correct", "accuracy", "streak", "best_streak", "resampled", "stable", "history"}`. `stable / resampled` = the number of re-asked rounds whose answers are exactly identical—this measures persona stability incidentally.

### 13.28 `GET /api/games/jury/catalogue`

```json
{
  "cases": [{"id", "title", "emoji", "defendants", "facts", "starting"}, …],
  "questions": [{"key", "label", "text"}, …],
  "min_jurors": 3, "max_jurors": 5,
  "default_rounds": 3, "max_rounds": 5,
  "verdicts": ["有罪", "无罪"], "confident_at": 70
}
```

Every `facts` in the case library is a short passage that jurors can discuss directly (including statements from both the plaintiff / defendant), and every `starting` is `无罪推定`. `questions` is the preset list for the second question—each juror will ultimately take a position on this question as well.

### 13.29 `POST /api/games/jury/run`

```json
{
  "city": "<slug>",
  "case_id": "parking",
  "agent_ids": [1, 2, 3],
  "rounds": 3,
  "question_key": "literal",
  "custom": null
}
```

Leave `case_id` blank + provide `custom = {title, defendants, facts}` = create your own questions. Duplicate IDs, a juror count outside 3–5, and blank IDs are all rejected with a 400 before the first model call. Return `{"job_id": "jury-xxxxxxxx"}`, then poll the line below.

### 13.30 `GET /api/games/jury/jobs/<job_id>`

`{id, kind, status, progress, message, finished_at, result?, error?}`. The shape of `result` when `status === "done"`:

```json
{
  "run_id", "city", "rounds",
  "case": {"id", "title", "emoji", "defendants", "facts", "starting"},
  "question": {"key", "label", "text"},
  "jurors": [
    {"agent_id", "name", "age", "job", "residence",
     "speeches": [{"round", "agent_id", "name", "text"}, …],
     "verdict": "有罪" | "无罪",
     "confidence": 0–100,
     "confident": true | false,
     "secondary_value": "可选的一句话",
     "quote": "陪审员写在选票上的理由"}
  ],
  "rounds_log": [{"round", "speeches": […]}, …],
  "tally": {
    "verdict": "有罪" | "无罪",
    "guilty", "not_guilty", "spread",
    "supporting": [{"agent_id", "name", "verdict", "quote"}, …],
    "dissenting": [{"agent_id", "name", "verdict", "quote"}, …]
  },
  "stats": {"jurors", "guilty", "not_guilty", "confident_guilty",
            "confident_not_guilty", "spread", "median_confidence"},
  "created_at"
}
```

`spread` = maximum confidence − minimum confidence; `median_confidence` = median confidence. When two jurors cast the same vote, the verdict defaults to not guilty, so a tied vote can never result in a conviction.

### 13.31 `GET /api/games/jury/runs`

`{"runs": [{job_id, run_id, city, case_title, emoji, verdict, guilty, not_guilty, spread, created_at}, …]}`, with the newest at the top. A match can also be lost—restarting the dashboard clears it.

### 13.32 `GET /api/games/commentary/catalogue`

```bash
curl -s http://localhost:<port>/api/games/commentary/catalogue
```

`{"stances": ["支持", "反对", "中立", "质疑"], "max_agents": 12}`. The four positions are the ones the model is required to choose from (plus a fallback 「Other」); they are not written into the catalogue because 「Other」 appears only when the model answers incorrectly.

### 13.33 `POST /api/games/commentary/run`

The request body accepts two shapes — single news + related news:

```bash
# Array format (main news first, related news after, up to 5 related items)
curl -s -X POST http://localhost:<port>/api/games/commentary/run \
  -H "Content-Type: application/json" \
  -d '{
        "city": "wuzhen",
        "agent_ids": [1, 2, 3],
        "news": [
          {"title": "地铁涨价方案公示", "body": "地铁票价从 2 元调到 3 元……", "source": "paste"},
          {"url": "https://x.test/related1"},
          {"title": "历史同类调价", "body": "……"}
        ]
      }'
```

```bash
# Single item + related (equivalent to wrapping url/body into news[0], and placing related afterward)
curl -s -X POST http://localhost:<port>/api/games/commentary/run \
  -H "Content-Type: application/json" \
  -d '{
        "city": "wuzhen",
        "agent_ids": [1, 2, 3],
        "body": "地铁票价从 2 元调到 3 元……",
        "title": "地铁涨价方案公示",
        "related": [
          {"url": "https://x.test/related1"},
          {"body": "……", "title": "历史同类调价"}
        ]
      }'
```

Each `url` is fetched server-side using `gaworld.io.web_scrape.fetch_news_excerpt`—if it cannot be fetched, the caller's `body` is used as the fallback, and `fetch_error` is written into the result. The response is a background job ID:

```json
{ "job_id": "commentary-c1f281be" }
```

**The main news is what defines the single-news case**: `news[0]` is the target of everyone's response, while subsequent `news[1:]` items are 「Related Reading」 and appear only as background in the prompt (each is truncated to at most 280 characters, with at most three included in the prompt). They **do not** independently produce a stance / intensity / comment — `nodes` always reflects the response to the main news.

### 13.34 `GET /api/games/commentary/jobs/<job_id>`

Progress polling. When `status: "done"`, `result` is a complete result:

```json
{
  "run_id": "c1f281be", "city": "wuzhen",
  "news": {"title": "地铁涨价方案公示", "body": "……", "source": "paste", "url": "", "fetch_error": ""},
  "related": [
    {"title": "历史同类调价", "body": "……", "source": "paste", "url": "", "fetch_error": ""}
  ],
  "nodes": [
    {"agent_id": 1, "name": "闫然", "stance": "反对", "strength": 80, "comment": "本来就贵", "triggered": true, "error": ""},
    {"agent_id": 2, "name": "林佳", "stance": "中立", "strength": 40, "comment": "再看看", "triggered": true, "error": ""}
  ],
  "stats": {
    "total": 2, "spoke": 2,
    "stance_counts": {"支持": 0, "反对": 1, "中立": 1, "质疑": 0, "其他": 0},
    "avg_strength": 60.0,
    "strongest": {"agent_id": 1, "name": "闫然", "stance": "反对", "strength": 80}
  },
  "summary": "整体偏反对，理由集中在票价已经高于周边城市。",
  "created_at": 1790329878.02
}
```

`related` is always an array (empty when there are no related entries); it carries no stance / intensity / comment and is displayed as 「Related Reading」 only in the frontend results area. `triggered` means 「this is a resident who actually took a position」—a resident counts only if they simultaneously fall into one of the four positions, satisfy `strength > 0`, and have a non-empty `comment`; residents who fall back to `其他` due to a JSON parsing failure, a missing `strength`, etc. are not included in `spoke`.

### 13.35 `GET /api/games/commentary/runs`

`{"runs": [{job_id, run_id, city, title, source, url, related_count, total, stance_counts, created_at}, …]}`, with the newest at the top. A comment can also be lost—restarting the dashboard clears it. `related_count` is the number of related news entries carried by this run.

### 13.36 `GET /api/games/roommate/catalogue`

Room layout + various limits, activity list + mood thresholds:

```json
{
  "max_agents": 6, "min_agents": 2,
  "default_tick_minutes": 5, "default_max_hours": 8,
  "max_ticks_per_request": 6,
  "rooms": [
    {"id": "kitchen", "label": "厨房", "x": 60, "y": 60, "w": 160, "h": 110},
    {"id": "living", "label": "客厅", ...},
    ...
  ],
  "activities": ["做早餐", "看书", ...],
  "mood_labels": [{"threshold": 0.6, "label": "兴高采烈"}, ...]
}
```

`rooms` is the same across all sessions—the frontend can render it as an SVG constant. `max_ticks_per_request = 6` is the maximum number of ticks that a single `tick` request can advance (to prevent abuse; click twice consecutively to run for half an hour).

### 13.37 `POST /api/games/roommate/start`

Open an apartment. **This step involves zero model calls**—it only loads the residents, assigns bedrooms, and seeds each person with an opening activity. The model is called only in subsequent `tick`.

```json
POST /api/games/roommate/start
{
  "city": "wuzhen",
  "agent_ids": [3, 7, 19],
  "vibe": "三个程序员合租，周末轮流做饭",
  "tick_minutes": 5,
  "max_hours": 6
}
```

Return the complete session (`id` / `residents` / `rooms` / `virtual_clock` / `events: []` / `relationships: {}`).
- `agent_ids`: at least 2 and at most 6, deduplicated.
- `tick_minutes` ∈ [1, 30], default 5.
- `max_hours` ∈ [1, 48], default 8.
- Leaving `vibe` blank is also allowed; the fallback is 「several compatible friends live in the same apartment」.

### 13.38 `POST /api/games/roommate/tick`

Advance N virtual ticks. **The model is called only when people meet**, so idle ticks incur no overhead.

```json
POST /api/games/roommate/tick
{"session_id": "roommate-1a2b3c4d", "steps": 1}
```

`steps` ∈ [1, 6], values beyond it are clamped. Returns the **latest** complete session—all resident states, all events, and all relationships are included, so the frontend can fully re-render with a single `tick` call. When the session reaches the deadline, `running = false` and `finished = true`; the next `tick` is automatically a no-op.

### 13.39 `GET /api/games/roommate/sessions[/<id>]`

```json
GET /api/games/roommate/sessions
{"sessions": [{"id": "roommate-1a2b3c4d", "city": "wuzhen", "vibe": "...", "tick_index": 12, "running": true, "finished": false, "created_at": 1791010001.0, "residents": ["闫然", "林佳", "蒋颂"]}, ...]}
```

Without an id, list all current sessions (only the owner's own); with an id, get the complete session. The `events` field is truncated to the most recent `MAX_EVENTS = 200` entries, but `events_truncated = true` tells you that there are more historically—to get everything, re-read `tick` once.

### 13.40 `POST /api/games/roommate/end`

The player stops early. The session is marked `finished`, the virtual clock stops at its current position, and the frontend switches to the "Ended" state. Sessions that have already been trimmed will not be revived; after completion, `tick` is always a no-op.

```json
POST /api/games/roommate/end
{"session_id": "roommate-1a2b3c4d"}
```

### 13.41 `POST /api/games/roommate/sessions/{id}/direct`

The command triggered by clicking furniture on the canvas. Send the resident to the specified room to perform an activity, without consuming virtual time or calling the model (or optionally making one call to write a single line of dialogue). Returns the updated session dict.

```json
POST /api/games/roommate/sessions/roommate-1a2b3c4d/direct
{
  "agent_id": 31,
  "activity": "看电视",        // 必须在 _DIRECT_ACTIVITIES 里
  "room": "living",            // 可选；不传则用 activity 的自然房间
  "note": "让小明去看电视"      // 可选；事件流会带
}
```

Error: 400 invalid activity name or the resident is not in the room; 404 unknown session id.

### 13.42 Runtime speed toggle (frontend)

In cohabitation mode, there is a group of `0.5× / 1× / 2× / 4×` buttons on the right side of the frontend toolbar that switch the rate at which virtual time advances:

- **0.5×**: one tick every 12 seconds, single-step (suitable for closely observing dialogue and movement)
- **1×**: one tick every 6 seconds, single-step (default)
- **2×**: one tick every 3 seconds, single-step
- **4×**: one tick every 1.5 seconds, pushing 2 steps each time (1 virtual hour / 4 real seconds)

Switching takes effect immediately (restarting `setInterval`), with no need to stop/restart the session; after the current tick finishes, the next round advances at the new speed. The underlying backend has no `/speed` endpoint—this is purely frontend polling cadence + step-count control.

Design trade-offs:

- **Why does 4× use steps=2 instead of steps=4**? The server-side `tick()` can advance at most 6 steps per call (`MAX_TICKS_PER_REQUEST = 6`), and more steps are more likely to bring the model to a hang; 2 steps at a time strike the sweet spot between "sense of time" and "model load".
- **Why not accelerate time on the server**? The clock is virtual, and frontend polling is merely a cadence choice; once server-side virtual time is accelerated, it becomes misaligned with residents' activity hour-bias (running at 4× from 8 AM would instantly jump to noon while the resident is still "making breakfast"), so acceleration happens on the frontend.

---

### 13.43 `GET /api/games/warzone/catalogue`

Scenario library and limits:

```json
{
  "scenarios": [
    {"id": "siege", "name": "围城战", "emoji": "🏰",
     "summary": "…", "days": ["第 1 天: …", "…"], "stock": {"食物": 50, "药品": 6, "燃料": 20, "守卫时间": 12}},
    {"id": "urban", "name": "现代都市围困", "emoji": "🏙️", …},
    {"id": "village", "name": "外族入侵下的小镇", "emoji": "🌾", …},
    {"id": "exodus", "name": "流亡途中", "emoji": "🛶", …}
  ],
  "max_agents": 8, "default_days": 7,
  "resources": ["食物", "药品", "燃料", "守卫时间"]
}
```

When choosing a scenario, check `stock`: the initial quantities of the four supplies determine whether it is a "main split-ending" scenario or a "main death-curve" scenario—the `食物 ÷ agent_ids ÷ 7 ≥ 1.5` scenario guarantees that no one dies.

### 13.44 `POST /api/games/warzone/run`

```bash
curl -s -X POST http://localhost:<port>/api/games/warzone/run \
  -H "Content-Type: application/json" \
  -d '{"city": "wuzhen", "agent_ids": [3, 10, 19, 39, 52, 71],
       "scenario_id": "siege"}'
```

Returns `{job_id}`. Too few people / a nonexistent scenario_id / missing fields in a custom scenario will all result in `400`, and the error message will identify the issue.

For a custom scenario, leave `scenario_id` empty and pass `custom` instead:

```json
{"custom": {
  "name": "雪崩困住的山村",
  "emoji": "🏔️",
  "days": ["第 1 天: …", "第 2 天: …", "……（每天一段，最长 7 段）"],
  "stock": {"食物": 24, "药品": 3, "燃料": 8, "守卫时间": 6}
}}
```

If `stock` is incomplete/all zeros → provide a set of default values; `days` must be non-empty (one scene per line). Enable `JobStore`; progress advances in `人数 × 天数 × 2 + 1` steps.

### 13.45 `GET /api/games/warzone/jobs/<job_id>`

`status ∈ {pending, running, done, failed}`; after completion, `result` is the entire siege:

```json
{
  "run_id": "9f2c81ab", "city": "wuzhen",
  "scenario": {"id": "siege", "name": "围城战", "emoji": "🏰",
               "stock_initial": {"食物": 50, "药品": 6, "燃料": 20, "守卫时间": 12}},
  "days": ["第 1 天: …", "…"],
  "residents": [{"agent_id": 3, "name": "…", "job": "…",
                 "health": 3, "hunger": 2, "morale": 2, "alive": true}, …],
  "log": [
    {"day": 0, "text": "第 1 天: …", "stock_before": {"…": 50, …},
     "proposals": [{"author_id": 3, "author_name": "…", "rationale": "…", "plan": […]}],
     "votes":    [{"voter_id": 3, "choice": "yes", "for": 1, "reason": "…",
                   "voter_proposal_idx": 0}, …],
     "tally":   {"0": 2, "1": 3},
     "winning_proposal": {"author_id": 19, "author_name": "…", "rationale": "…", "plan": […]},
     "distributed": ["食物→#3(2)", "燃料→#19(1)"],
     "stock_after": {"食物": 48, …},
     "aggregate": {"yes": 5, "no": 1, "abstain": 0, "dissent_rate": 0.17,
                   "food_gini": 0.12, "food_values": {"3": 2, "10": 0, …}},
     "deaths": []}
  ],
  "stats": {"mortality": 0.0, "dissent_rate": 0.21,
            "food_gini": 0.34,
            "avg_moral_distress": 2.5,
            "depleted_first": "药品",
            "strongest_id": 19,
            "most_excluded_id": 39},
  "essay": "…"
}
```

`tally` is the vote count by proposal index (0-based); `distributed` is the list of items from the plan **actually executed that day** that actually reached the warehouse (items with insufficient inventory are silently skipped). `essay` is the post-battle summary model call, and on failure it is `""`.

### 13.46 `GET /api/games/warzone/runs`

All sieges run in this dashboard (≤ 20), in reverse chronological order, each with `job_id` + `run_id` + dynasty name + `created_at`; use `job_id` to review the full results.

### 13.47 `GET /api/games/timeslip/catalogue`

Dynasty library and people / scene limits:

```json
{
  "dynasties": [
    {"id": "tang_revolt", "dynasty": "唐 · 安史之乱", "emoji": "🔥",
     "frame": "公元 756 年，长安陷落前夜。…",
     "stages": ["城门口的粮车被扣了，…",
                "掌柜拒收旧钞，…",
                "夜里有传言说河西军再过三天就到；…",
                "第二天清早，街头贴了县令的安民告示，…"]},
    {"id": "song_reform",   "dynasty": "宋 · 王安石变法", "emoji": "📜", "frame": "…", "stages": […]},
    {"id": "ming_censor",   "dynasty": "明 · 嘉靖朝",     "emoji": "⚖️", "frame": "…", "stages": […]},
    {"id": "qing_foreign",  "dynasty": "清 · 咸丰朝",     "emoji": "🪖", "frame": "…", "stages": […]},
    {"id": "republic",      "dynasty": "民国 · 抗战前夕", "emoji": "🚂", "frame": "…", "stages": […]},
    {"id": "reform",        "dynasty": "改开 · 1984",     "emoji": "🛠️", "frame": "…", "stages": […]}
  ],
  "min_agents": 2, "max_agents": 8,
  "min_stages": 2, "max_stages": 6, "default_stages": 4
}
```

Each dynasty comes with 4 scene segments (`stages`). If there are fewer than 4 segments, run only those that exist; if there are more than 6, truncate to 6. A custom dynasty must provide `name`, `frame`, and `stages`.

### 13.48 `POST /api/games/timeslip/run`

```bash
curl -s -X POST http://localhost:<port>/api/games/timeslip/run \
  -H "Content-Type: application/json" \
  -d '{"city": "wuzhen", "agent_ids": [3, 10, 19, 39, 52, 71],
       "dynasty_id": "tang_revolt", "stages": 4}'
```

Returns `{job_id}`. Fewer than 2 people / more than 8 people / an unrecognized `dynasty_id` / out-of-range `stages` will all result in `400`.

For a custom dynasty, leave `dynasty_id` empty and pass `custom` instead:

```json
{"custom": {
  "name": "北宋 · 汴京",
  "emoji": "🏮",
  "frame": "公元 1082 年，开封府。",
  "stages": ["一段场景", "另一段场景", "……（每行一幕，最少 2 段、最多 6 段）"]
}}
```

Enable `JobStore` background job; progress advances by `stages + 1`—one model call per scene, writing all the time travelers' dialogue + inner monologues.

### 13.49 `GET /api/games/timeslip/jobs/<job_id>`

After running `result`:

```json
{
  "run_id": "ab12cd34", "city": "wuzhen",
  "dynasty": {"id": "tang_revolt", "dynasty": "唐 · 安史之乱", "emoji": "🔥",
              "frame": "…", "stages": ["…", "…", "…", "…"]},
  "agent_ids": [3, 10, 19, 39],
  "cards": [{"agent_id": 3, "name": "…", "job": "…"}, …],
  "stages": [
    {"index": 0, "text": "城门口的粮车被扣了，…",
     "stage_mood": "行情乱了一阵，人心还没定。",
     "reactions": [
       {"agent_id": 3, "name": "…", "line": "古人口吻一句话", "inner": "现代内心独白",
        "scores": {"era_fit": 92, "stability": 75, "inner_conflict": 35}},
       …
     ]},
    …
  ],
  "stats": {"agents": 6, "stages": 4,
            "moods": "行情乱了一阵，…; …",
            "most_in_period": {"agent_id": 10, "name": "…"},
            "least_in_period": {"agent_id": 39, "name": "…"},
            "most_torn": {"agent_id": 52, "name": "…"},
            "residents": [{"agent_id": 3, "name": "…", "job": "…",
                           "line_count": 4,
                           "best_line": "…",
                           "scores": {"era_fit": 80, "stability": 78, "inner_conflict": 42}}, …]},
  "essay": "…",
  "scoring_note": "era_fit / stability / inner_conflict 是从台词文本里推导的启发式评分…"
}
```

`scores` is computed by deterministic code, not provided by a judge model—when citing the score in the paper, remember to include `run.scoring_note` (this is a heuristic, not human-provided); the number of `reactions` must equal the length of `agent_ids`, and missing ones will be filled in by `_parse_reactions` using the placeholder 「（This participant did not speak.）」/`「我得先稳住。」`.

### 13.50 `GET /api/games/timeslip/runs`

All traversals run by this dashboard (≤ 20), in reverse chronological order, each carrying `job_id / run_id / dynasty / emoji / agents / stages / created_at`, with `job_id` used to review the full results.

---

## 14. Add a New Game

1. **Backend**: Add a `/api/games/<game>/…` branch to `games_api.handle_get` / `handle_post`. Follow the pattern of the persuasion game: make the LLM entry point an injectable parameter (`answer_fn=` / `judge_fn=`) so tests do not touch the network; keep state in memory and do not write to the city bundle. If the logic exceeds roughly one hundred lines, put it in a separate module and only forward to it from the branch—the disaster mode does exactly this (only two lines of `if path.startswith(...)` in `disaster_api.py`, `games_api`). Do not make games that require many calls a synchronous interface; use `JobStore` from `gaworld/apps/game_jobs.py` to start a background job + progress (one store per game—do not share it, or game A’s jobs endpoint will be able to query game B’s jobs). For games that require only one or two calls per session, do not create a job; return synchronously as in `guess_api`. **Long-session games** (the session resides in memory and the frontend repeatedly polls by tick) should follow `roommate_api`—do not create `JobStore`; maintain your own `_SESSIONS` dictionary and three public methods, `tick()` / `end()` / `get_session()`. Use `MAX_TICKS_PER_REQUEST` with `tick()` to cap the maximum number of ticks advanced per request (to prevent abuse), and lock the deadline once at session creation using `opening_clock_minutes` to avoid recomputing it on every tick and causing drift.
2. **Frontend**: Add a `site/dashboard/<game>.html` + `.js`, reusing the styles from `games.css`. The frontend for long-session games needs a play/pause control + tick button, with the entire view re-rendered after each tick (resident positions, dialogue bubbles, event stream, relationship matrix). Draw all fixed elements (rooms, furniture) in the SVG floor plan once, and place resident avatars in a `<g>` layer that follows the data.
3. **Entry point**: Add a `.game-card` card to `games.html`, with the Chinese and English copy in `site/dashboard/locales/{zh-CN,en}.json`.
4. **Tests**: Add a TestCase to `tests/test_games_api.py`, or put it in a separate `tests/test_<game>_api.py`. Long-session games must test at least four things: zero calls during an idle tick, the model is called exactly once after an interaction is triggered, the relationship matrix is symmetric, and the session ends on time at the deadline.
5. **OpenAPI**: Add 5 paths for the new game to `gaworld/apps/openapi.py::_games()`—catalogue / sessions / sessions/{id} / start / tick / end—and modify them verbatim following the `roommate` section. `tests/test_openapi.py` scans all paths and fails if they are not registered.
6. **Real Dialogue (turns) and Player Commands (direct)**: If residents interact in a long-session game, add a `turns: list[{"who": str, "text": str}]` field to the `Event` data class to store each raw line of dialogue (do not flatten it into a string), so the frontend can highlight bubbles turn by turn and expand the entire exchange in the side panel. If players can advance the plot (e.g., click furniture / issue a command to someone), add a `direct_*` function + `POST /sessions/{id}/direct` endpoint, with `Event.kind="direct"` distinguishing system-triggered actions from player commands; the endpoint must be registered in `openapi.py`, must have an activity whitelist that rejects invalid input, and must accept requests only when the state is valid (not ended / person is in the session).

The lobby is a static page with no catalogue endpoint—adding a game only means adding a card; there is no need to modify the backend registry again.

---

## 15. Troubleshooting Checklist

| Symptom | Cause | Fix |
| --- | --- | --- |
| The opponent dropdown says “This city has no residents” | The city `agents.csv` is empty | `python -m gaworld.city add-agents <city> --size 100`, or switch to another city |
| An error appears at startup and the status bar turns red | The LLM cannot be reached (key / DNS / provider is not configured) | Check `dashboard_config.json::llm.providers` and `output/logs/` |
| The opponent responds like customer support rather than a resident | That person’s profiles.md profile is missing, leaving only a CSV row | Add the profile, or switch to a resident with a complete profile |
| The person was clearly persuaded, but it is judged “not persuaded” | The question is too open-ended, and the follow-up answers contain no comparable conclusion | Rewrite the question as a binary choice and start a new game |
| “Recent games” is empty | The dashboard was restarted | Normal: games are stored only in memory (rumors / referendums / disasters each have separate archives in `output/games/`, used only for evaluation) |
| The chat round limit has been reached, but the user still wants to continue | A game’s round limit is set when it starts | Start a new game with a larger `max_turns` |
| Many people are labeled “Other” in disaster mode | The model did not follow the JSON format (common with smaller models) | Switch to a more compliant provider; the original text is still on the card, so inspect what it said first |
| Disaster mode runs slowly | The overhead is `人数 × 幕数`, and calls are made sequentially | Select fewer people, or try one act first |
| The action distribution is almost identical in every act | The disaster scenario itself does not escalate | The built-in three-act disaster is progressive; in a custom disaster, later acts must be **genuinely worse** |
| A custom disaster advances only one act | The scenario box contains only one line | Write one act per line and add enough lines before running it |
| A rumor game has “0 relationships” | The selected people are scattered across different neighborhoods, with no coincidences involving colleagues or peers | Select “🎲 Random Two Neighborhoods,” or select entire groups by neighborhood |
| A rumor spreads everywhere in one hop | Only one neighborhood was selected—everyone within it knows everyone else | Select two neighborhoods and see whether it can cross over |
| Everyone selects “verify privately” | The rumor does not personally affect this group, so no one has a motive to spread it | Choose one that directly affects their interests (money / children / livelihood), or select a different group |
| Someone displays “Has not heard” | They are isolated in the relationship graph, or the chain never reached them | Normal: this is exactly what the game is designed to reveal; to make them hear it, designate them as a seed |
| It stops after only 1–2 rounds | The wavefront has no new people to reach—each person speaks only once, and when no one is willing to spread it further, it ends | Expected behavior; to see more rounds, switch two people, add a debunker, or use a different community |
| The propagation tree has only one or two hops | There are enough rounds, but no one selects “forward” | Expected result—most rumors genuinely struggle to spread; try another rumor or another group |
| A referendum passes 14:0 with no disagreement | No one loses under the proposal | Change it to a version where some people benefit while others pay; all built-in proposals have costs |
| The propaganda message is written, but fewer votes are cast | Residents perceive the message as moral coercion | This is a real result, not a bug; try different wording and run it again to compare |
| “Other” appears among the votes | It still cannot be parsed after asking again | Switch to a more compliant provider; this vote is not counted for either side |
| The profile is empty in the identity-guessing game | That resident has no section in profiles.md | Switch to another person, or add the profile—without one, everyone relies on luck |
| Three follow-up questions produce three different answers | The profile cannot support this question | Normal: this is exactly what the follow-up questions measure, and it is recorded under “profile stability” |
| The two proposals in the two-team competition look nearly identical | The teams’ approaches are too similar | Make the two approaches genuinely mutually exclusive (blocking vs. easing, spending money vs. changing conditions) |
| The score is close, but “the evaluator’s winner and score do not match” is displayed | Normal: the two proposals are indeed close | Add another round, or try a different team configuration to see which approach works better for them |
| A team member says “This approach will not work for me” | Also an expected result—this is exactly where the team configuration matters | To see a reversal, move them to the other team |
| “A” cannot be selected when assigning teams | One team already has 5 members | Remove someone first, or place them on the other team |
| The novel game remains stuck at “Not Started” | The task is running in the background, but the progress bar is not displayed; switching pages loses the job | Do not switch pages midway; wait for it to finish. 10,000 words / 8 chapters usually takes 1–2 minutes |
| A character suddenly disappears from the novel | The outline omitted them, and the background process writes only the characters specified in outline | When rewriting the outline, assign every character who should appear to the corresponding chapters |
| The word count differs greatly (target is 10000, but the actual result is 15000 or 6000) | The model estimates word counts by chapter, and the budget is scaled proportionally | A rerun normalizes the target in `_allocate_budgets`; check stats.on_target first |
| The chapter reads like it was written by an “author” rather than as an archive entry | There are no paragraphs in that resident’s profiles.md to reference | Add to the archive (`gaworld/city` will write `add-agent`), or switch to someone with a complete profile |
| The “Download Markdown” button is greyed out | It is not finished yet, or the previous result was lost | Wait for the progress bar to finish before clicking it; restarting the dashboard will clear all game results |
| The cover synopsis is too formulaic (“a novel about…”) | The synopsis used the built-in summary prompt, but the model still fell back to a template | This is model degeneration; to avoid it, write your own outline and make the central conflict concrete |
| A storyline in Storyline → Character Arcs stays pinned at 0 throughout | Although the character is in the main group, the model barely developed them—they almost never appear in the chapter text | Rerun with a different LLM, or emphasize in the outline that “this person must do something in Chapter N” |
| The chapter flow node is hollow | The model returned an empty string for that chapter | Inspect that model call in `output/logs`; usually, running it once again resolves the issue |
| The co-presence relationship graph has no “isolated” annotation, even though someone is unconnected | That character has same-chapter counterparts, but each appears only once—the lines are too thin to notice | Check the `co_occurrences` array: counterparts with count=1 are still drawn, but the lines are visually too thin |
| The jury size cannot be set to more than 4 people | There are too many eligible people for the case, so the list is already full | If you cannot decide on the “headcount,” keep 3 people; verdicts with fewer than 3 people will be very fast and fragile |
| The co-living mode canvas does not respond to mouse clicks | The current session has ended or is not running; the frontend ignores clicks | Click “▶ Continue” to resume the session; or start a new session |
| Clicking furniture in co-living mode does not open a selection | The mouse hit non-interactive furniture (a rug / curtains / a window frame) | Try clicking pixels closer to the center of the furniture; any kind not listed in `FURNITURE_ACTION` will not respond |
| No event appears in the stream after issuing a command in co-living mode | The backend rejected it—the activity name is not in `_DIRECT_ACTIVITIES`, or the agent_id is not in the session | The client will display a red banner saying “Command rejected”; check which activities the furniture you clicked supports |
| Nothing happens after co-living mode starts | It starts paused by default; click “▶ Continue” | Time will then begin to advance; to control it yourself, use the “+1 tick” button to step forward |
| The event stream in co-living mode runs extremely fast / is filled with “having lunch” | The pacing is too short, so each 5-minute tick causes the model to trigger every pair | Set `tick_minutes` to 10–15, or reduce the number of residents to 2–3 |
| The entire game stops after only 6 ticks | `MAX_TICKS_PER_REQUEST = 6` and `tick()` can each advance at most 6 ticks | Change it to two consecutive runs (the frontend’s “+6 ticks” button), or use `steps` to raise the limit for a long burst |
| “Co-living mode” is stuck at 16:00 | The session has reached its deadline (`opening_clock + max_hours × 60`) | To see more, start a larger `max_hours` (up to 48); or click “▶ Continue Previous” next to a finished session to open a new one |
| All moods on the dashboard have dropped to zero | Mood decaying toward 0 is by design—the highlights of the first hour will not persist | New events will raise them again; set `max_hours` to 24 to see a long-term profile |
| Residents’ avatars are crowded together | The room is too small for 4+ people | This is realistic—they are cooking or watching a show together; to separate them, adjust their activities in the outline at `vibe` (if the model can distinguish between them) |
| A speech bubble remains over the pair who last talked | The bubble follows the “most recent interaction event,” not the current activity | The bubble disappears when nobody interacts; wait for their next meeting |
| The trial finishes, but the verdict says “not guilty” despite a 3:0 guilty vote | “Not guilty” appeared only once | This is a bug; please file a bug report |
| The sentencing question column is misaligned / the answer is empty | One juror’s LLM response did not contain valid JSON | Open “Download Markdown” to inspect the raw output; this is a prompt parsing failure, and more robust error handling will be added in the next version |
| The second question has only 3 options listed | It is hard-coded in `SENTENCE_QUESTIONS` | To add a new sentencing dimension, modify the preset in `gaworld/apps/jury_api.py` |
