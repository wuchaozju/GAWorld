# From equal origins to economic persistence across five generations of simulated families

## Abstract

How long can an economic position acquired by chance persist when families start with equal resources and each generation draws new employment shocks? We coupled GAWorld’s admissions module to a five-generation model of 200 family lines. Across 128 seeds we varied resource carryover, a threshold for applying to higher education and access to employment contacts. With all three channels active, household resource ranks correlated at 0.698 between generations four and five and at 0.280 between generations one and five. Among families starting in the highest and lowest fifths of the first generation, 35.45% and 11.17%, respectively, reached the highest fifth in generation five. Randomly reassigning contacts while retaining four per family reduced the first-to-fifth correlation to 0.095. Removing the application threshold reduced it to 0.037. Strong associations across adjacent generations coexisted with declining persistence of the original ranking. The magnitudes depend on the stipulated rules for resource transmission and employment.

**Keywords** intergenerational mobility, household resources, educational access, employment networks, agent-based modelling

## Research question

When children of families near the top of a wealth distribution also rank highly, the observation leaves open which families will occupy the top several generations later. Consider a society that allocates scarce educational places and well-paid jobs each generation. Even if every family starts with identical resources, the first allocation creates differences. Subsequent family support, entry conditions and employment contacts could preserve this early ordering or allow new shocks to displace it.

Economic research has long considered family investment and the transmission of economic outcomes [1]. Studies using adoption data have examined the relationship between family environment and wealth accumulation in adulthood [2]. Rank-based measures describe the correspondence between parents’ and children’s economic positions [3]. Connections across socioeconomic groups have also been studied in relation to geographical differences in upward mobility [4]. We translate these questions into a numerical experiment in which transmission channels can be switched off individually. We do not import parameter estimates from these studies or estimate mobility for any specific locality.

We distinguish two questions. After each allocation, how closely does the new generation’s ranking track its immediate parents? After four transitions, how much association remains with the first generation? Reporting only the first measure makes it difficult to distinguish recent advantages from persistent positions held by the same lineages.

## Five-generation model

Each world contains 200 family lines, each contributing one new member per generation. Every household starts with resource index W equal to one and premium-job indicator H equal to zero. We generate generations one through five in sequence. No permanent ability parameter passes down a family line. Each generation receives fresh job scores and income shocks. All institutional arrangements for a given seed share these draws. W tracks transferable economic resources in model units without a household balance sheet.

### Application and admission

Each generation has one undergraduate programme with 60 places. Families whose previous W meets threshold t submit a single preference. Applicants receive equal priority. The experiment calls GAWorld’s admissions matching function with the generation number as the batch index. When applications exceed capacity, the programme orders applicants by a hash of seed, batch, programme key and family identifier. An offer sets E to one. Rejected applicants and non-applicants receive zero. The programme key is `study` and family identifiers range from 1 to 200. The model assumes an immediate labour market benefit from receiving an offer. It omits course completion, tuition payments and dropout. The application threshold is a condition imposed for this experiment.

### Family contacts and jobs

We sort families stably by increasing parental W and place each successive block of five in a fully connected group. Each family has four contacts. S is the share of the other four parents who held premium jobs, excluding the family itself. A randomised comparison retains the number of contacts and block size but permutes family order independently each generation. Total job supply remains fixed in every scenario.

A member’s job score is U + 0.45 × E + c × S, where U is an independent uniform draw between zero and one. The 60 highest scores receive premium jobs and H equal to one. All others receive ordinary jobs and H equal to zero. Lower identifiers break ties. The income index is Y = 0.70 + 0.80 × H + Z, with Z drawn independently and uniformly from −0.25 to +0.25. New resources equal a times parental W plus (1 − a) times current Y. This weighted average isolates carryover while omitting inheritance taxes, equilibrium wages and joint household decisions.

### Institutional settings and measures

We crossed carryover a of zero or 0.30, application threshold t of zero or 0.90, and contact weight c of zero or 0.30. In addition to these eight combinations, we modified the full setting one feature at a time by shuffling contacts, changing t to 0.80 or 1.00, or changing a to 0.15 or 0.45. This gave 13 scenarios. Initial W satisfies every threshold and initial S is zero. First-generation offers and jobs are therefore identical within seed. A positive weight on current income preserves the same first-generation ranking.

We calculated Spearman correlations between two generations’ resource ranks within each seed and averaged across 128 seeds with equal weights. The top and bottom quintiles each contain 40 families. We also measured the fraction of each starting group whose descendants reached the highest fifth. Independent rankings would yield an expectation of 20%. Families compete for places and jobs, making outcomes dependent within a world. We calculated paired Monte Carlo standard errors across scenarios as the sample standard deviation of within-seed differences divided by the square root of 128.

## Adjacent ranks diverge from the founding order

**Table 1. Mean rank correlations and probability of reaching the top fifth with all channels active. Starting groups refer to generation one.**

| Generation | With parent | With first | From top | From bottom |
|---|---:|---:|---:|---:|
| 2 | 0.655 | 0.655 | 58.34% | 1.68% |
| 3 | 0.693 | 0.482 | 47.52% | 5.16% |
| 4 | 0.696 | 0.366 | 40.57% | 8.42% |
| 5 | 0.698 | 0.280 | 35.45% | 11.17% |

The rank correlation of generation five with generation four was 0.698, with a Monte Carlo standard error of 0.0027. Relative to generation one it was 0.280, standard error 0.0064. Among children of the top and bottom fifths of generation four, 65.21% and 0.59%, respectively, reached the top fifth in generation five. These probabilities capture recent household differences. Grouping by the first generation left a smaller gap of 24.28 percentage points in the probability of reaching the top fifth in generation five.

In the final transition, children of families in the highest and lowest parental quintiles differed by 84.39 percentage points in admission rates and 68.69 points in premium employment rates. A mean of 71.10 people per world met the application threshold and a mean of 60 received offers. Differences in access arose despite identical admissions priority because parental resources determined entry into the applicant pool. Job scores then reflected admission and the previous occupations of other group members.

## Removing transmission channels

**Table 2. Mean correlations of family resource ranks. The first three columns identify active channels.**

| Carryover | Threshold | Contacts | Gen. 4–5 | Gen. 1–5 |
|---|---|---|---:|---:|
| Off | Off | Off | 0.003 | −0.003 |
| Off | Off | On | 0.198 | 0.000 |
| Off | On | Off | 0.261 | 0.004 |
| Off | On | On | 0.452 | 0.112 |
| On | Off | Off | 0.356 | 0.004 |
| On | Off | On | 0.527 | 0.037 |
| On | On | Off | 0.580 | 0.097 |
| On | On | On | 0.698 | 0.280 |

With the other two channels active, removing the application threshold lowered the first-to-fifth correlation by 0.243, paired standard error 0.0063. Removing the contact bonus or resource carryover lowered it by 0.183 and 0.168, with standard errors of 0.0051 and 0.0042. The changes cannot be added. Removing one channel can alter grouping, eligibility and competition in subsequent generations. With only the application threshold active, the first-to-fifth correlation was 0.004, illustrating how the effect of removing a channel depends on the remaining transmission rules.

Keeping the contact bonus but shuffling group membership yielded a first-to-fifth correlation of 0.095, a decrease of 0.185 from the full setting, paired standard error 0.0051. The number of contacts stayed fixed while parental jobs ceased to cluster by resource rank by design. Moving the threshold from 0.90 to 0.80 or 1.00 yielded first-to-fifth correlations of 0.170 and 0.308. Moving carryover from 0.30 to 0.15 or 0.45 yielded 0.199 and 0.373. These one-at-a-time checks leave other network structures and labour market rules unexamined.

## Discussion and conclusion

The model generated rank differences that lasted several generations from equal initial conditions. Persistence follows from explicitly specified transmission channels. Economic position carries no permanent label. The first shocks determine which families gain an early advantage and each subsequent allocation can reorder them. Examining only the final parent-child pair could lead an observer to overstate how strongly the founding order survives.

The experiment used GAWorld’s admissions rule with separately specified household updates, group formation and employment allocation. It ran neither the full city life cycle nor a language model. Grouping immediate neighbours in wealth rank imposes strong homogeneity. Real ties may cross economic boundaries, persist over time or dissolve after migration. One descendant per family, a fixed number of jobs and an immediate competitive benefit from admission further constrain interpretation. Follow-up work could vary tie duration and referral rules while preserving degree and cross-group mixing, then calibrate ranks and transitions against independent family records. These experiments support reporting adjacent-generation associations alongside persistence from a fixed starting cohort. Each describes a different time horizon.

## Data and reproducibility

We used NumPy 2.4.6 default_rng with integer seeds 700 through 827. We drew a five-by-200 array of U values, a matching array of Z values and five independent permutations of 200 families, in that order. Each generation used match in `gaworld/education/admissions.py` with an in-memory database and manual_report enabled to stop at the offer stage. We checked each distinct applicant pool by sorting independently with rank from `gaworld/education/catalog.py`. The accompanying `mobility.csv` gives scenario and generation means, standard deviations across seeds and paired differences from the full setting. The three positions in each binary scenario code indicate carryover, threshold and contact weight in that order.

## References

[1] Becker GS, Tomes N. 1979. [An equilibrium theory of the distribution of income and intergenerational mobility](https://doi.org/10.1086/260831). Journal of Political Economy 87, 1153–1189.

[2] Fagereng A, Mogstad M, Rønning M. 2021. [Why do wealthy parents have wealthy children?](https://doi.org/10.1086/712446). Journal of Political Economy 129, issue 3.

[3] Chetty R, Hendren N, Kline P, Saez E. 2014. [Where is the land of opportunity? The geography of intergenerational mobility in the United States](https://doi.org/10.1093/qje/qju022). Quarterly Journal of Economics 129, 1553–1623.

[4] Chetty R et al. 2022. [Social capital I: Measurement and associations with economic mobility](https://doi.org/10.1038/s41586-022-04996-4). Nature 608, 108–121.
