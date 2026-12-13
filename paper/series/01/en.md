# Does social marginality foster creativity in generative agents?

## Abstract

Having few acquaintances, experiencing rejection and joining a niche cultural group can all place someone at the margins of a community. Each exposes a generative agent to different information. We varied contact lists and personal histories in two paired studies in one synthetic GAWorld community. Among 44 adults who exchanged network positions in pairs, agents scored 0.040 points lower on a creativity scale from 0 to 4 when they had fewer contacts than when they had more (95% interval [−0.210, 0.131]). In a second study we simulated five 18-month histories for each of 100 adults and assessed a stratified sample of 24. After one year, the largest positive contrast was +0.219 points for participation in niche cultural activities (Holm-adjusted p = 0.341 across four comparisons). Six months after ordinary conditions resumed, the contrast was −0.104. Weighting by the community distribution of contact counts preserved the opposite signs. We found little evidence of a sustained creative advantage. The findings motivate experiments that vary network position, accumulated experience and access to memories separately.

**Keywords** generative agents, social networks, creativity, synthetic community, paired comparisons

## What changes at the margins of a network?

A resident with five neighbours might exchange ideas with them daily. Someone with many contacts might rarely gain admission to group activities. If their solutions to a creative task differ, contact counts alone tell us little about the information or experiences behind that difference. Burt linked good ideas to connections that span gaps between groups [1]. Counting contacts does not establish whether they provide redundant information. Kim and colleagues proposed that the creative consequences of rejection depend on an independent self-concept [2]. These accounts concern different interventions and give little reason to expect a common average effect.

Generative agents allow researchers to replace environmental descriptions while retaining personal profiles. One architectural approach stores experiences and retrieves them to guide action [3]. This capability creates an identification problem. Reading a short contact list and reading a year of rejected applications could affect performance through different routes. We asked whether swapping residents' positions in a network changes creative performance. We then held initial positions fixed and asked whether any differences following a year of exposure would persist once ordinary external conditions resumed.

## Two paired studies

### Community and position exchange

Population seed 3 yielded 120 fictional residents with 720 reciprocal ties spanning family, colleagues, neighbours and voluntary friendships. Twenty minors appeared only in the network. Of 100 adults, 23 had 5 to 8 direct contacts, 55 had 9 to 14 and 22 had 15 to 21. Adults at the two extremes averaged 51.3 and 40.6 years of age, respectively. Nine adults in the first group and 15 in the last were employed. A cross-sectional comparison would therefore mix differences in contacts with differences in profile composition.

All adults answered the tasks in their original positions. We shuffled the two extreme groups separately using seed 20261213, formed 22 pairs and exchanged positions within pairs. Each of the 44 paired adults answered the tasks a second time. Responses under original and exchanged positions were interleaved in independent sessions. Age, occupation, income and psychological state stayed fixed. The model received a different contact count and list of everyday roles together. This design measures their joint contribution and cannot isolate the effect of adding one acquaintance. For each resident we subtracted the score with more contacts from the score with fewer contacts, then averaged the two differences within each exchange pair.

### Exposure and recovery

The second study reused the original community. Each adult followed one ordinary history and four separate intervention histories, giving 500 trajectories and 9,000 monthly records. Histories for the same resident shared initial profiles and monthly random draws under event seed 7313. Events did not pass between histories. Interventions lasted 12 months. All histories returned to ordinary external conditions in months 13 to 18. Monthly rules generated the events and states. The language model read the records at assessment.

Social exclusion reduced the probability of acceptance when a place was available from 85% to 15%. The loneliness condition reduced the probability of feeling understood after a private conversation from 80% to 15%. Material scarcity reduced a monthly allowance for household supplies from 100 to 60 points. The niche culture condition kept activity topics and duration constant while moving public events into small, self-organized groups. The typical audience fell from about 65 to 5 per 100 residents. This manipulation concerned distribution channels and audience size. None of the four interventions directly changed the scoring rule.

Eight adults sampled at random from each contact stratum yielded 24 residents. They answered under all five histories at months 12 and 18, producing 240 submissions. Inputs included cumulative events, records from months 3 and 9 and the current month, financial security, withdrawal and closeness to friends. Month 18 inputs retained earlier memories and omitted the previous answers. The comparator at each assessment was the same resident's ordinary history at that month.

### Creativity and inference

Creativity entails originality and effectiveness [4]. In one task residents used a cardboard box, scissors, tape and cotton thread to solve an everyday problem. In the other they had five minutes to help 12 strangers find neighbours with shared interests without phones, public speaking or disclosure of names. Each of two rating rounds shuffled answers by task into batches of 12. Judges received the task, rubric, temporary identifiers and answers. They scored originality and usefulness separately from 0 to 4. We took the lower score and averaged across tasks and rounds. This rule limits compensation for weakness on either dimension. An additional programmatic check examined tool cabinet lending procedures separately.

We drew 2,000 bootstrap samples with replacement from exchange pairs in the first study and from residents in the second. We report marginal 95% percentile intervals. Two-sided tests used 5,000 random sign flips of the paired differences. The position study specified one primary composite contrast. In the history study we applied Holm's procedure [5] to the four primary month 12 contrasts at a familywise error rate of 0.05. Other time points, component outcomes and our additional population weighting and individual tracking were exploratory.

## Results

### Opposing individual changes after a position exchange

The original network's two extreme groups each averaged 1.750 points, compared with 1.786 in the middle group. The 44 residents who exchanged positions averaged 1.733 with fewer contacts and 1.773 with more. The difference computed before rounding was −0.040 (95% interval [−0.210, 0.131], p = 0.715). Enumerating all 4,194,304 sign assignments across 22 pairs gave p = 0.709. Nineteen residents scored higher with fewer contacts, seven tied and 18 scored lower. Exploratory differences were +0.006 for originality and −0.131 for usefulness.

### Distinct histories yielded no consistent advantage

Across all 100 adults, mean admissions to activities fell from 40.86 under ordinary conditions to 4.65 under exclusion. In the loneliness condition, residents felt understood in 7.41 of 48 conversations on average, compared with 38.06 normally. The mean accumulated shortfall in supplies reached 281.69 points under scarcity and zero otherwise. Residents in the niche condition spent all 24 cultural activity hours at small-group events. These checks establish the input differences. They leave open how the model used that information.

**Table 1. Composite differences from the same resident's ordinary history**

| History | Month 12 | 95% interval | Holm p | Month 18 |
|---|---:|---:|---:|---:|
| Exclusion | −0.135 | [−0.333, 0.062] | 0.488 | +0.042 |
| Loneliness | −0.021 | [−0.229, 0.188] | 0.938 | +0.042 |
| Scarcity | −0.146 | [−0.302, 0.010] | 0.377 | +0.042 |
| Niche culture | +0.219 | [0.000, 0.417] | 0.341 | −0.104 |

Intervals and adjusted tests apply to month 12. The intervals have no multiplicity correction. Ordinary histories averaged 1.896 and 1.906 at the two assessments. At month 12 the niche condition scored 0.167 points higher on the box task and 0.271 higher on the neighbour task. Its composite contrast changed by −0.323 points by month 18 (paired interval [−0.625, −0.010], unadjusted two-sided sign-flip p = 0.062). The two methods give different decisions near zero. This exploratory result does not establish a reversal.

### Sample composition and persistence within residents

The original analysis assigned each contact stratum a weight of one third. We recomputed within-stratum contrasts from individual scores and applied the adult community proportions of 0.23, 0.55 and 0.22. Month 12 contrasts for exclusion, loneliness, scarcity and niche culture became −0.175, −0.127, −0.120 and +0.227 points, respectively. The loneliness comparison was sensitive to weighting, partly because the middle stratum averaged −0.344 points. With only eight residents per stratum these estimates cannot establish stable subgroup differences.

At month 18 the weighted niche contrast was −0.153. Linking assessments showed that of the 12 residents who scored higher under niche participation at month 12, four still scored higher, three tied and five scored lower at month 18. Selecting initial high scorers invites regression to the mean. This count describes overlap between assessments.

## Discussion and conclusion

The two studies expose distinct measurement problems. Contact lists omit the actual flow of information. Swapping lists cannot establish whether agents acquire ideas through exchanges across groups. Rich personal histories change both the content of retrieved memories and the current state that the model reads. A follow-up could independently randomize access to early memories and current state, then vary information redundancy at a fixed contact count. This would separate contributions from retrieval cues, accumulated state and information channels.

Measurement precision also limits interpretation. Correlations between rating rounds were 0.719 and 0.720 in the two studies. In the history study, 238 submissions produced exactly two qualifying cabinet procedures, leaving little discrimination. Both studies used the same type of ChatGPT subscription backend for generation and judging. Exact model versions and generation randomness were uncontrolled. Each resident produced one response per condition and time point, so repeated scoring cannot quantify variation across independent generations. Shared networks and rating batches may induce dependence. The intervals exclude uncertainty from choosing a community or model.

For this community and these tasks, neither fewer contacts nor the four histories yielded reliable creative advantages. The niche participation contrast merits replication in independent communities with different generation models and independent judges. These findings cannot identify the effects of exclusion or deprivation on human creativity or justify imposing adversity on people.

## Data and verification

Both protocols were saved locally before formal responses. The repository directories `social-creativity-20261213` and `long-creativity-20261213` under `output/research/` contain `protocol.json`, `scores.csv` and `summary.json`. Join the first score file by resident and exchange pair and the second by resident and month. The accompanying `contrasts.csv` supplies exact sign-flip tests and contrasts weighted by the adult population. Position counts describe residents while tests use pairs. The offline replay options in `gaworld/creativity/position.py` and `gaworld/creativity/history_study.py` reconstruct scores from the saved responses.

## References

[1] Burt, R. S. 2004. [Structural Holes and Good Ideas](https://doi.org/10.1086/421787). American Journal of Sociology 110, 349–399.

[2] Kim, S. H., Vincent, L. C. & Goncalo, J. A. 2013. [Outside advantage: Can social rejection fuel creative thought?](https://doi.org/10.1037/a0029728). Journal of Experimental Psychology: General 142, 605–611.

[3] Park, J. S. et al. 2023. [Generative Agents: Interactive Simulacra of Human Behavior](https://doi.org/10.1145/3586183.3606763). Proceedings of UIST.

[4] Runco, M. A. & Jaeger, G. J. 2012. [The Standard Definition of Creativity](https://doi.org/10.1080/10400419.2012.650092). Creativity Research Journal 24, 92–96.

[5] Holm, S. 1979. [A Simple Sequentially Rejective Multiple Test Procedure](https://www.jstor.org/stable/4615733). Scandinavian Journal of Statistics 6, 65–70.
