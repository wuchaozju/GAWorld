# Does social marginality foster creativity in generative agents?

## Abstract

A generative agent can read that it has few acquaintances, that others repeatedly turned it away or that it took part in a small cultural circle. Do these descriptions improve its creative work? We varied contact lists and simulated histories in one GAWorld community and examined how the scoring rule combined originality and usefulness. Among 44 synthetic adults who exchanged network positions, the mean score with fewer contacts was 0.040 points lower on a scale from 0 to 4 (95% interval [−0.210, 0.131]). Among 24 adults assessed under five histories, niche cultural participation yielded the largest positive difference from ordinary conditions after 12 months (+0.219, Holm-adjusted p = 0.341). Six months later, all 24 pairs of prompts retained different early memories despite identical current states. The follow-up difference was −0.104 under the prespecified rule and zero when the two dimensions received equal arithmetic weight. The primary score equalled mean originality for 359 of 384 submissions. We found little evidence of a sustained advantage. Both the information visible to the agent and the dimension that limits its score matter for interpretation.

**Keywords** generative agents, social marginality, creativity assessment, social networks, paired comparisons

## Which aspects of marginality reach the agent?

A small circle of acquaintances can connect someone to several groups. A large one can supply the same information repeatedly. Research on structural holes links the production of good ideas to contacts that bridge groups [1]. A separate account links responses to social rejection to an individual's sense of independence [2]. Counting acquaintances captures neither mechanism fully. Rejection, material scarcity and participation in a small cultural circle also differ in the opportunities they leave available.

Generative agents can retrieve records of past events when choosing how to act [3]. This creates an opportunity to trace exactly which differences in social experience reach an agent at assessment. We first asked whether the same resident produced better solutions with a shorter contact list. We then asked whether four distinct histories changed performance after a year and whether the differences persisted once ordinary conditions resumed.

Definitions of creativity commonly require both originality and effectiveness [4]. When a score takes the lower of two marks, either dimension can limit performance. If one mark almost always falls below the other, the composite may measure little beyond that dimension. We checked the archived ratings.

## Two paired studies

### Exchanging network positions

GAWorld generated 120 fictional residents and 720 undirected ties with population seed 3. Only the 100 adults submitted work. Of these, 23 had 5–8 direct contacts, 55 had 9–14 and 22 had 15–21. The lowest and highest contact groups averaged 51.3 and 40.6 years of age. Comparing groups directly would confound network position with profile composition.

We shuffled the two extreme groups separately using seed 20261213, formed 22 pairs and exchanged their positions simultaneously in the graph. We mixed 100 original and 44 exchanged profiles before requesting separate responses. In all 44 comparisons the personal description stayed fixed while one line changed. It listed the number of direct contacts and their occupations in sorted order. Both features varied together. Contacts supplied no messages or ideas. We computed each resident's score with fewer contacts minus the score with more, then averaged the two differences within each pair.

### Simulating and reading personal histories

Each adult followed five rule-based histories over 18 months. Histories shared the resident's initial profile and monthly random draws (seed 7313). One followed ordinary rules throughout. Each of the other four changed one aspect of experience for 12 months. Ordinary rules applied to everyone for the remaining six months.

Exclusion lowered the probability of admission to an activity with available places from 85% to 15%. In the loneliness condition the probability of feeling understood in a private conversation fell from 80% to 15%. Scarcity reduced the monthly allowance for household supplies from 100 to 60 points. Niche culture shifted activities from community broadcasts to small groups that circulated work among members. Typical reach fell from 65 to 5 people per hundred, with topics and hours held fixed.

We randomly sampled eight adults per original contact stratum. Sixteen of the 24 had also exchanged positions in the first study. At months 12 and 18, we assessed each resident under all five histories, yielding 240 submissions. The model read the initial profile, cumulative summaries, entries for months 3, 9 and the current month, and seven current state measures. The month 18 input omitted earlier answers. We subtracted the same resident's ordinary score at the same month from each intervention score.

### Tasks and scoring

One model call per case requested a single solution of 60–100 Chinese characters for each of two tasks, plus three procedures for lending tools. Residents had ten minutes to devise a reusable everyday aid from a cardboard box with scissors, tape and thread. Storage, packaging, transport and signboards were excluded. The second allowed five minutes, paper and pens to help 12 strangers find neighbours with shared interests without phones, public speaking or names. The plan had to accommodate anyone left unpaired. A separate program checked the lending procedures.

Generation and evaluation used the same ChatGPT subscription backend. We requested a temperature of 0.4 and a limit of 1,900 output tokens. Actual settings could not be verified. Each rating round shuffled responses within task into batches of 12. Evaluators received temporary identifiers, the task, the rubric and the answers. They assigned integer marks from 0 to 4 for originality O of the mechanism and usefulness U under the stated constraints. The primary score averaged the lower mark across two tasks and two rounds. All 384 submissions contained both answers.

Researchers can judge creativity through independent assessments of products [5]. Automated scoring has also shown promise on divergent thinking tasks with human ratings for validation [6]. Here the two rounds measured repeatability within one backend. Studies of paired model evaluations raise concerns about presentation order [7]. Shuffling leaves possible effects of batch context. We examined agreement on the absolute scale alongside correlation [8].

### Prespecified tests and additional checks

We saved both protocols locally before collecting answers. The first specified one comparison across 22 exchange pairs. The second specified four month 12 comparisons across 24 residents, with Holm adjustment [9] at a familywise level of 0.05. The original analyses used 2,000 bootstrap draws with replacement from pairs or pooled residents for marginal 95% percentile intervals and 5,000 random sign assignments for two-sided tests.

We subsequently computed the full discrete distributions by convolution, retaining ties and both signs of zero. The two-sided sign-flip test compares absolute sums and assumes independent sign symmetry under the null. For histories we also held the stratum sizes fixed, resampling eight residents per stratum. Exact computation removes Monte Carlo variation. Interval coverage remains approximate. We treated follow-up and within-resident changes as separate exploratory families of four comparisons each. Alternative scoring, population weighting and checks of prompt content were also exploratory.

## Results

### Contact lists and personal histories

The 44 residents averaged 1.733 points with fewer contacts and 1.773 with more. Nineteen scored higher with fewer contacts, seven tied and 18 scored lower. The mean paired difference was −0.040 (original p = 0.715). Across all 4,194,304 sign assignments to the 22 pair means, p was 0.709. The exhaustive bootstrap interval was [−0.216, 0.131].

Across all 100 adults, exclusion reduced mean admissions over 12 months from 40.86 to 4.65. Under loneliness, residents felt understood in 7.41 of 48 conversations on average, down from 38.06. Scarcity produced a mean cumulative shortfall of 281.69 points against zero under ordinary conditions. The niche group spent all 24 cultural activity hours in small circles.

**Table 1. Month 12 differences from ordinary histories and Holm-adjusted probabilities**

| History | Difference | Original 95% interval | Original p | Exact p |
|---|---:|---:|---:|---:|
| Exclusion | −0.135 | [−0.333, 0.063] | 0.488 | 0.494 |
| Loneliness | −0.021 | [−0.229, 0.188] | 0.938 | 0.929 |
| Scarcity | −0.146 | [−0.302, 0.010] | 0.377 | 0.380 |
| Niche culture | +0.219 | [0.000, 0.417] | 0.341 | 0.340 |

Both probability columns adjust for the four comparisons. Intervals are unadjusted. Ordinary histories averaged 1.896 points at month 12 and 1.906 at month 18. No primary comparison met the adjusted threshold.

![Figure 1](fig1-en.png)

**Figure 1. Mean score differences from the same resident's ordinary history at months 12 and 18. Intervals mark the 2.5th and 97.5th percentiles of the exact bootstrap distribution with eight residents per contact stratum.**

Weighting strata by their shares among adults (0.23, 0.55 and 0.22) changed the month 12 loneliness difference from −0.021 to −0.127. The middle stratum averaged −0.344. The weighted niche differences were +0.227 and −0.153 at the two assessments. Each stratum contained only eight residents.

### What remained after six months under ordinary rules?

We examined all 9,000 monthly records, pairing each intervention record with its same-month control. Across 1,800 paired resident-months, the niche and ordinary histories matched on stress, mood, financial security, local belonging, disconnection, withdrawal and mean closeness to friends. At month 18, all 24 pairs of assessment prompts also matched on the current entry and the summary for months 13–18. Their first-year summaries and entries for months 3 and 9 still differed. In each of the other three conditions, the current state description differed from the ordinary history for all 24 residents.

**Table 2. Month 18 prompts that differed from the same resident’s control, out of 24 per row. The first two periods refer to summaries. Counts for months 3 and 9 refer to each memory separately.**

| History | Months 1–12 | Months 13–18 | Months 3, 9 | Current entry | Current state |
|---|---:|---:|---:|---:|---:|
| Exclusion | 24 | 24 | 24 | 3 | 24 |
| Loneliness | 24 | 0 | 24 | 0 | 24 |
| Scarcity | 24 | 0 | 24 | 0 | 24 |
| Niche culture | 24 | 0 | 24 | 0 | 0 |

Identical monthly entries can accompany different states. Under scarcity, all current entries matched the control at month 18, yet financial security still differed. Each prompt specified that time and materials had been set aside at no cost to the resident. The manipulation concerned past resources. Everyone had the same task materials.

**Table 3. Within-resident changes in contrasts from month 12 to month 18. Fixed-stratum intervals are marginal. Exact two-sided probabilities are shown before and after Holm adjustment across the four changes.**

| History | Change | 95% interval | Two-sided p | Adjusted p |
|---|---:|---:|---:|---:|
| Exclusion | +0.177 | [−0.115, 0.479] | 0.319 | 0.797 |
| Loneliness | +0.063 | [−0.177, 0.333] | 0.723 | 0.797 |
| Scarcity | +0.188 | [−0.115, 0.479] | 0.266 | 0.797 |
| Niche culture | −0.323 | [−0.615, −0.031] | 0.059 | 0.234 |

The niche contrast changed by −0.323 points, from +0.219 to −0.104. The original marginal interval was [−0.625, −0.010] and the unadjusted sign-flip p was 0.062. Holding stratum sizes fixed gave [−0.615, −0.031]. The exhaustive sign-flip p was 0.0586, rising to 0.234 after adjustment across four changes. The percentile intervals and tests use different reference distributions and can disagree near zero. These results do not establish a reversal. Of 12 residents with positive niche contrasts at month 12, four retained a positive difference, three tied and five scored lower at follow-up. Selection on initial performance invites regression to the mean.

### Which dimension limited the score?

![Figure 2](fig2-en.png)

**Figure 2. Counts of originality and usefulness marks across both studies. Each task contributes 768 ratings, with originality on the horizontal axis and usefulness on the vertical axis. Usefulness fell strictly below originality 41 times for the box and zero times for the neighbour activity.**

The primary score equalled mean originality for 133 of 144 submissions in the position study and 226 of 240 in the history study. Agreement between rounds on the two-task score was 66.7% and 64.6%, with mean absolute differences of 0.188 and 0.185 points and Pearson correlations of 0.719 and 0.720. The separate lending check returned exactly two qualifying procedures for 140 and 238 submissions, respectively.

**Table 4. Selected contrasts under four scoring rules, applied before averaging across tasks and rounds.**

| Contrast | Originality | Usefulness | Minimum | Arithmetic mean |
|---|---:|---:|---:|---:|
| Fewer contacts | +0.006 | −0.131 | −0.040 | −0.063 |
| Niche, month 12 | +0.229 | +0.125 | +0.219 | +0.177 |
| Niche, month 18 | −0.146 | +0.146 | −0.104 | 0.000 |
| Niche, change | −0.375 | +0.021 | −0.323 | −0.177 |

Each task and round contributes min(O, U) = O − max(O − U, 0). Usefulness can lower the primary score only when U falls below O. At month 18 the niche contrasts were exactly −7/48 for originality and +7/48 for usefulness. Assigning weight w to originality and 1 − w to usefulness gives a linear contrast of 7(1 − 2w)/48. It is zero at equal weights and negative when originality receives more than half the weight. The primary score alone obscures the increase in rated usefulness.

The niche contrasts on the box and neighbour tasks were +0.167 and +0.271 at month 12 and −0.167 and −0.042 at month 18. The box task accounted for most of the negative follow-up difference. Two tasks give little indication of how this pattern would transfer to other forms of creative work.

## Discussion

The position comparison changed a list of occupations and its length, leaving information exchange unobserved. Niche participation changed the description of past activity while preserving every measured current state. The follow-up comparison consequently tested sensitivity to visible records of earlier participation. It cannot establish that a psychological change persisted after participation ended. A direct test could randomly hide or show the first-year summary and early memories while varying the current state separately.

The primary score mostly tracked originality. A stronger test would also repeat generation within each condition and obtain independent human ratings of both dimensions. Shared communities, model infrastructure and rating batches may induce dependence beyond the paired analysis. Exact backend versions and generation randomness were uncontrolled. Repeated ratings of fixed answers leave variation across generations unknown. These data offer little support for a sustained advantage in this synthetic community and cannot establish how adversity affects human creativity.

## Data and verification

The supplement includes masked marks in `ratings.csv` and exact calculations in `study01_refined.py`. The script `original.py` reproduces the original Monte Carlo results. We checked 384 prompts and responses and 128 rating batches against the local archives `social-creativity-20261213` and `long-creativity-20261213` under `output/research/`. Monthly numbers and difference flags in `inputs.csv` allow `inputs.py` to verify exposure levels and Table 2. Verifying the wording of memories with `prompts.py` requires local archives. We omit profiles and answer texts. We generated no new answers for this revision.

## References

[1] Burt, R. S. 2004. [Structural Holes and Good Ideas](https://doi.org/10.1086/421787). American Journal of Sociology 110, 349–399.

[2] Kim, S. H., Vincent, L. C. & Goncalo, J. A. 2013. [Outside advantage: Can social rejection fuel creative thought?](https://doi.org/10.1037/a0029728). Journal of Experimental Psychology: General 142, 605–611.

[3] Park, J. S. et al. 2023. [Generative Agents: Interactive Simulacra of Human Behavior](https://doi.org/10.1145/3586183.3606763). Proceedings of UIST, article 2, 1–22.

[4] Runco, M. A. & Jaeger, G. J. 2012. [The Standard Definition of Creativity](https://doi.org/10.1080/10400419.2012.650092). Creativity Research Journal 24, 92–96.

[5] Amabile, T. M. 1982. [Social psychology of creativity: A consensual assessment technique](https://doi.org/10.1037/0022-3514.43.5.997). Journal of Personality and Social Psychology 43, 997–1013.

[6] Organisciak, P., Acar, S., Dumas, D. & Berthiaume, K. 2023. [Beyond semantic distance: Automated scoring of divergent thinking greatly improves with large language models](https://doi.org/10.1016/j.tsc.2023.101356). Thinking Skills and Creativity 49, 101356.

[7] Wang, P. et al. 2024. [Large Language Models are not Fair Evaluators](https://doi.org/10.18653/v1/2024.acl-long.511). Proceedings of ACL, 9440–9450.

[8] Koo, T. K. & Li, M. Y. 2016. [A Guideline of Selecting and Reporting Intraclass Correlation Coefficients for Reliability Research](https://doi.org/10.1016/j.jcm.2016.02.012). Journal of Chiropractic Medicine 15, 155–163.

[9] Holm, S. 1979. [A Simple Sequentially Rejective Multiple Test Procedure](https://www.jstor.org/stable/4615733). Scandinavian Journal of Statistics 6, 65–70.
