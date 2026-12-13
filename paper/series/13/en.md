# One resident, many lives: How the order of six events shapes a decade

## Abstract

Two residents with identical starting conditions experience the same events, including a job loss and a single training opportunity. How far apart can they end up if only the order changes? We used GAWorld personality functions to generate 100 fixed profiles and assigned each to 20 sequences. One event occurred per year for six years, followed by four common years without events. Across 2,000 trajectories, sequence accounted for 89.63% of the variance in final balances and 7.87% of the variance in a binary action indicator. Enumerating all 720 orders per profile yielded 91.35% and 7.97%, respectively. Equalizing balances, support and stress after year six left a within-person balance range of 0.88 units because qualifications survived. Equalizing qualifications as well eliminated the gap. These shares describe the annual equations and the chosen profiles.

**Keywords** life course, path dependence, parallel worlds, event order, variance decomposition

## When an opportunity arrives

A resident has set aside enough money to live on during training. If an invitation arrives first, the resident can qualify and use the extra earnings to absorb a later job loss. If unemployment arrives first, the same resident may miss the only opportunity to enrol. Both histories contain the same events, yet their records can differ for years.

Life-course research examines the timing of transitions in their social setting [1]. Work on cumulative advantage asks when earlier differences persist through access to resources and opportunities [2,3]. Experiments with parallel social worlds have exposed separate groups to the same cultural products and compared the resulting histories [4]. We restrict this idea to one source of variation, the order of a fixed set of events, and separate contributions from profiles, sequences and their interaction.

Two propositions guide the analysis. First, a stock accumulated over time and a current action may respond differently to event order. Second, qualifications acquired earlier can preserve differences even after living conditions converge. Equalizing every persistent state must bring the future paths of a given resident back together. This last prediction provides a check on the implementation.

## Fixed residents and changing sequences

We drew Big Five profiles for residents 1 to 100 using GAWorld's `prior_traits` with seed 1313. The correlation matrix was the identity. Scores were rescaled within each dimension and clipped. Personality remained fixed throughout the decade. We used `trait_modifier` to obtain a saving modifier d and a social encounter modifier s, and `style_fit` to obtain a predisposition b to advance a task. All three calls set the residual ratio to zero. These three values were the only routes by which profiles entered the experiment.

Each history contained one training opportunity E, job loss U, windfall W, stable relationship R, episode of exclusion I and move M. Using Python seed 913, we drew permutations of EUWRIM without replacement within each draw. Each new order was included with its reverse. Previously selected sequences were skipped until the set contained 20 distinct orders. Every resident faced every order. Years seven to ten contained no new events. We also enumerated all 720 orders under the baseline specification, yielding 72,000 trajectories including the primary sequences.

## How annual states retain a history

The equations below define a reduced annual model for the experiment. It uses the personality functions while leaving the citywide economic, relationship and language model pipelines inactive. Balance C starts at 1 and may become negative. Support S and stress T start at 0.5 and 0.3. Qualification Q starts at zero. Event letters in the equations equal one in their year of occurrence and zero otherwise. L clips a value to the unit interval.

If E arrives and the opening balance is at least 0.8, Q permanently becomes one. The threshold represents a reserve requirement. No tuition is deducted. Updates then proceed in the following order. The word old marks a previous-year value.

**Balance** C = old C + 0.4(d − 1) + 0.22Q + W − U − 0.35M.

**Support** S = L[0.5 + 0.8(old S − 0.5) + 0.20(s − 1) + 0.32R − 0.26I − 0.16M].

**Stress** T = L[0.3 + 0.65(old T − 0.3) + 0.15 × low balance + 0.12(0.5 − S) + 0.20U + 0.14I]. Low balance equals one when updated C is below 0.5.

The annual welfare index is L[0.5 + 0.08(C − 1) + 0.3(S − 0.5) − 0.4(T − 0.3)]. The action indicator equals one when b + 0.22Q + 0.16(S − 0.5) − 0.5(T − 0.3) exceeds zero, denoting an inclination to advance a task. Both are constructed indicators. Neither measures a resident's self-report or completed work.

## Allocating variance in a balanced design

We averaged each outcome across orders for each profile, then across profiles for each order. The population variances of these two sets of means give the profile and sequence components. Subtracting both from total variance leaves their interaction. There is one deterministic outcome per cell and no separate estimate of random error. We also calculated the range across sequences for each resident and averaged those ranges. For a binary indicator, this average equals the fraction of residents who ever changed their choice across sequences.

**Table 1. Variance shares at year ten in the primary experiment. The first three numerical columns are percentages. Ranges retain each measure's own units.**

| Outcome | Profile | Order | Interaction | Mean range |
|---|---:|---:|---:|---:|
| Qualification | 4.84 | 86.75 | 8.41 | 1.000 |
| Balance | 8.06 | 89.63 | 2.31 | 2.200 |
| Support | 79.62 | 20.38 | 0.00 | 0.121 |
| Stress | 47.81 | 12.77 | 39.42 | 0.154 |
| Welfare index | 28.32 | 63.18 | 8.49 | 0.262 |
| Advance task | 69.64 | 7.87 | 22.49 | 0.330 |

Each of the 100 residents qualified in some sequences and missed training in others. Only 33 residents produced opposite action indicators at year ten. Qualification contributed to the balance repeatedly, whereas the action measure depended on a fixed predisposition and a decision threshold. The mean within-person support range contracted from 0.296 at year six to 0.121 at year ten, approximately the initial range multiplied by 0.8 to the fourth power. The balance range expanded from 1.32 to 2.20 over the same period. Four uneventful years allowed these measures to move in opposite directions.

## Which states must be equalized?

**Table 2. Interventions using the same 20 orders. Balance and welfare are mean within-person ranges at year ten. The final column counts residents whose action varied across orders.**

| Rule | Balance | Welfare | Residents |
|---|---:|---:|---:|
| Reserve of 0.8 | 2.20 | 0.262 | 33 |
| Reserve of 0.5 | 2.20 | 0.232 | 30 |
| No requirement | 1.10 | 0.140 | 7 |
| Equal C, S and T at year six | 0.88 | 0.070 | 29 |
| Also equalize qualification | 0.00 | 0.000 | 0 |

Lowering the reserve raised the share qualifying from 53.65% to 91.25%. Every person still missed training in at least one history. Removing the reserve left five years between the earliest and latest qualification dates, producing a balance gap of exactly 5 × 0.22. Under the original threshold, restoring balance, support and stress to their starting values at the end of year six left only qualification differences. The remaining four years regenerated a balance range of 4 × 0.22. Setting qualification to one for everyone as well made all histories of each resident coincide.

Across all possible orders, sequence explained 63.22% of the variance in welfare and 7.97% of the variance in the action indicator. Some contrasts were more sensitive to the sample of histories. When training occurred in the first versus last three event years, the qualification rates were 80.0% and 27.3% in the primary design. Enumeration yielded 70.0% and 33.73%. Moving training also changes the positions available to the other events. These comparisons cannot isolate the return to advancing training by one year.

## Discussion and conclusion

The size of a surviving gap depends on the state retained and the outcome measured. Repeated enrolment, depreciation of qualifications or renewed support after relocation could alter the differences here. The equations set the strength of the links between personality, saving and action. Consequently, these variance shares cannot estimate the contributions of nature and nurture in people. Changes in values or identity were outside the measurement model.

The experiment offers an operational test for a specific form of path dependence. Differences survive the end of external shocks and then the equalization of short-term conditions. They disappear when one additional persistent difference is removed. Under these equations, qualifications meet that test. Application to a real setting would require independent estimates of reserve requirements, the recurrence of opportunities and the duration of returns.

## Data and reproducibility

The file `lives.csv` contains individual outcomes at years six and ten for five specifications. The file `permutations.csv` records year-ten means across residents for all baseline orders. The supplement `study13.py` calls three functions from `gaworld/personality/plugin.py` and `gaworld/personality/traits.py`. It regenerates individual records and decomposes variance before aggregating the exhaustive run.

## References

[1] Elder GH Jr. 1998. [The life course as developmental theory](https://doi.org/10.1111/j.1467-8624.1998.tb06128.x). Child Development 69, 1–12.

[2] DiPrete TA, Eirich GM. 2006. [Cumulative advantage as a mechanism for inequality: A review of theoretical and empirical developments](https://doi.org/10.1146/annurev.soc.32.061604.123127). Annual Review of Sociology 32, 271–297.

[3] Dannefer D. 2003. [Cumulative advantage/disadvantage and the life course: Cross-fertilizing age and social science theory](https://doi.org/10.1093/geronb/58.6.S327). Journals of Gerontology Series B 58, S327–S337.

[4] Salganik MJ, Dodds PS, Watts DJ. 2006. [Experimental study of inequality and unpredictability in an artificial cultural market](https://doi.org/10.1126/science.1121066). Science 311, 854–856.
