# Can a rule that sustains cooperation spread through an artificial society?

## Abstract

A rule that sustains cooperation when everyone uses it may perform differently when residents can change how they judge one another. We embedded GAWorld's trust update in a repeated helping game with 20 conditional helpers and four persistent refusers. With three bystanders per decision and a 3% probability of failed execution, conditional helpers helped one another on 1.02% of late opportunities when observers penalized every refusal. The rate reached 91.35% when observers excused refusals directed at people they distrusted. Starting with equal numbers of the two rules and allowing payoff-based imitation yielded 34.73%. Wider observation increased adoption of the contextual rule while reducing cooperation. Faster trust repair raised cooperation in the mixed population to 94.42% with three bystanders. Adoption, maintenance and repair capture different features of a norm. Residents chose between two supplied rules throughout.

**Keywords** indirect reciprocity, private reputation, norm diffusion, conditional cooperation, artificial societies

## How should an observer interpret a refusal?

A refuses to help B. Should C lower her assessment of A? If B has repeatedly refused to help others, C may think A had a reason. But C and A may have seen different parts of B's history. Allocating future help according to a person's previous actions is a classic setting for indirect reciprocity [1]. More elaborate assessments incorporate the recipient's reputation [2]. Disagreement among private records can change the conditions under which cooperation persists [3,4].

Two questions follow. How much cooperation survives when all observers apply a given rule? If observers can switch rules according to the recent payoffs of their peers, does the eventual popularity of a rule predict how much help people receive? The first question concerns performance under uniform adoption. The second allows private records and assessment rules to change at different rates. We measured both in a common experimental setting.

## Conditional help and private records

Each world contained 24 residents. Twenty attempted to help recipients whom they trusted at least 0.60. Four always refused. In each of 100 rounds a fresh random permutation placed residents around a circle. Everyone decided whether to help the next person and had an opportunity to receive help from the previous person. Successful help cost the donor one point and earned the recipient three points. An intended act of help failed with probability 0.03. Observers saw only that no help was given. There were no fines, central enforcers or public reputation scores.

Every observer initially trusted every person at 0.75. The recipient and a sample of the remaining 22 bystanders witnessed each decision. Only conditional helpers used the records. One assessment rule penalized every failure to help. The contextual rule excused a refusal if the observer's own trust in the recipient was below 0.60. An observer who was also the recipient retained the initial self-rating and therefore never excused a refusal directed at them. This detail yields a control condition in which both rules must agree whenever only the recipient observes the act.

A penalty called GAWorld's `apply_betrayal` with unit severity and a distinct signature per donor and round, subtracting 0.18 from trust. Other relationship fields tracked by that function had no role in decisions. Observed help added 0.04 to trust in the donor. Trust was bounded between zero and one. Actions and excuses used records at the start of each round. All updates were applied at its end. Payoffs, the repair increment and the imitation process were experimental assumptions.

## When assessments change

Two fixed populations assigned all 20 conditional helpers either to the unconditional penalty rule or to contextual assessment. The mixed population initially assigned ten residents to each rule by alternating identifier. At the end of every ten rounds, each conditional helper sampled one of the other 19 uniformly. The observer copied the peer's assessment rule if the peer had earned a strictly higher score over those ten rounds. Everyone updated simultaneously and scores were cleared. Existing trust remained intact. Residents could never imitate the four persistent refusers. Innovation beyond the two rules was excluded by design.

Seeds 0 to 63 paired the circles, execution errors, witness permutations and potential models for imitation. For each world we calculated the fraction of opportunities between conditional helpers that led to actual help during rounds 81 to 100. We averaged these fractions equally across worlds. We also recorded help directed to persistent refusers and the share using contextual assessment after the final imitation step. Three observation levels and three additional sensitivity conditions were each crossed with three assessment regimes, yielding 1,152 worlds.

## Maintaining cooperation and spreading a rule

**Table 1. Observation and cooperation. The first three outcome columns give late helping rates among conditional helpers. The last gives final adoption of contextual assessment in the mixed population. All rates are percentages.**

| Bystanders | Penalize all | Contextual | Mixed | Final adoption |
|---|---:|---:|---:|---:|
| 0 | 94.43 | 94.43 | 94.43 | 45.70 |
| 3 | 1.02 | 91.35 | 34.73 | 45.86 |
| 22 | 0.00 | 97.06 | 13.81 | 75.08 |

When only recipients observed the interaction, the two rules agreed on every decision. Three bystanders separated the two fixed populations by 90.33 percentage points, with a paired Monte Carlo standard error of 0.57 points. This difference occurred alongside equally low assistance to persistent refusers. All three populations provided them with zero help during the final observation window at this level of visibility.

When all other residents could observe each decision, the uniformly contextual population sustained a helping rate of 97.06%. In mixed populations, increasing observation from three to 22 bystanders raised the mean final share using contextual assessment from 45.86% to 75.08%. Meanwhile, the helping rate fell from 34.73% to 13.81%. In 20 of the 64 fully visible mixed worlds, all observers used contextual assessment after the last update. Their mean helping rate over the preceding 20 rounds was only 28.59%. Universal adoption could have occurred late. This retrospective subset cannot establish the long-run outcome after adoption.

## The cost of recovering trust

**Table 2. Sensitivity with three bystanders. Error is the probability of failed help. Repair is the trust gained per observed success. Remaining columns report late helping percentages among conditional helpers.**

| Error | Repair | Penalize all | Contextual | Mixed |
|---|---:|---:|---:|---:|
| 0.03 | 0.04 | 1.02 | 91.35 | 34.73 |
| 0 | 0.04 | 5.65 | 99.41 | 61.40 |
| 0.03 | 0 | 0.00 | 7.39 | 0.91 |
| 0.03 | 0.12 | 87.74 | 97.07 | 94.42 |

A single unexcused refusal at the initial trust level reduces the rating from 0.75 to 0.57. One observed success restores it to 0.61. After two consecutive penalties, trust stands at 0.39. At least six observed successes are then needed with a repair increment of 0.04, compared with two at 0.12. Accumulated penalties thus change the number of visible opportunities required to regain eligibility. A distrusted donor remains free to help other recipients, but repairing a particular relationship requires that the original observer witness the act.

Removing execution errors left the four persistent refusers in place and preserved the possibility of penalizing a justified refusal. The unconditional penalty group recovered to only 5.65% cooperation. Increasing the repair increment to 0.12 under the original error rate raised cooperation to 87.74% in that group. Comparisons of assessment rules therefore need to specify how quickly positive acts can undo prior losses.

## Discussion and conclusion

An assessment rule sustained high cooperation under uniform assignment yet coexisted with low cooperation when residents could imitate peers. Residents could change the rule they used while continuing to make decisions from private trust records accumulated earlier. One way to isolate the effect of these records would be to assign a common rule at a fixed round, randomize whether trust is reset and replay identical opportunities thereafter.

The experiment measured neither moral convictions nor motives in human groups. It establishes no evolutionary stability result. Persistent refusers, random matching, precise payoff comparisons and a ten-round learning cycle are strong assumptions. Within this deliberately restricted population, the capacity to sustain help, the diffusion of a rule and the rate of trust repair require separate measurement.

## Data and reproducibility

The file `norms.csv` gives the settings and three outcomes for every world. The supplement `study09.py` calls `gaworld/moral/reputation.py` and updates directed records in memory. Equality of behaviour across rules with zero bystanders provides an implementation check. The standard error for the main comparison uses the sample standard deviation of the 64 paired differences divided by eight.

## References

[1] Nowak MA, Sigmund K. 1998. [Evolution of indirect reciprocity by image scoring](https://doi.org/10.1038/31225). Nature 393, 573–577.

[2] Ohtsuki H, Iwasa Y. 2006. [The leading eight: Social norms that can maintain cooperation by indirect reciprocity](https://doi.org/10.1016/j.jtbi.2005.08.008). Journal of Theoretical Biology 239, 435–444.

[3] Uchida S. 2010. [Effect of private information on indirect reciprocity](https://doi.org/10.1103/PhysRevE.82.036111). Physical Review E 82, 036111.

[4] Hilbe C, Schmid L, Tkadlec J, Chatterjee K, Nowak MA. 2018. [Indirect reciprocity with private, noisy, and incomplete information](https://doi.org/10.1073/pnas.1810565115). Proceedings of the National Academy of Sciences 115, 12241–12246.
