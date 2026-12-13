# When copying makes friends less alike in a changing social network

## Abstract

Friends may agree because similarity helped them become friends or because they copied one another later. We separated these processes in a controlled experiment using the GAWorld friendship module. Twenty-four residents met at random for 84 days and could copy a friend's binary preference each week. We subtracted the agreement expected from the final population composition from agreement across friendships. Across 64 paired seeds, enabling weekly copying with probability 0.25 raised excess agreement by 4.67 percentage points when feedback was independent of similarity. It lowered excess agreement by 10.65 points when similar pairs were more likely to receive positive feedback. Both directions persisted when inactive ties were retained. Rescoring the final friendships with initial preferences revealed a change in the composition of the friendship network. The sign of the aggregate response depended on how interaction histories affected later ties.

**Keywords** homophily, social influence, dynamic networks, peer copying, paired simulation

## Two routes to agreement

Two neighbours may already prefer a morning run when they meet. A pleasant conversation may lead to further exchanges and a friendship. Another pair may initially keep different hours, then adopt the same routine after becoming friends. A census on the last day could record the same relationship and the same preferences in either case. Research on homophily links similarity to the formation of social ties [1]. Opportunities to meet also constrain the set of possible friends [2]. Observational network data can confound selection with influence [3], motivating longitudinal approaches that model behaviour and ties together [4].

Here we ask a narrower question. If an investigator switches on a known copying rule, must agreement among friends increase? Copying one friend can bring a resident into agreement with that person while moving the resident away from several others. A change in preference can also affect which relationships qualify as friendships later. We held meeting opportunities constant, varied the two processes independently and scored the last network twice.

## From random meetings to reciprocal ties

Each world started with 24 strangers numbered from 1 to 24. The two preferences alternated by identifier, giving 12 residents of each type. A daily random permutation assigned consecutive residents to 12 disjoint pairs. Each resident therefore met one person per day for 84 days. In the absence of selection, each encounter generated positive feedback with probability 0.60. Under selection, this probability was 0.85 for residents with the same current preference and 0.35 for residents with different preferences. All other encounters were neutral. Selection operated through the probability that an encounter advanced the relationship. It left meeting partners unchanged across the paired worlds.

GAWorld's `record_encounter` routine opened reciprocal acquaintance records. Positive feedback added one point and neutral feedback preserved the score. Three points promoted both acquaintances to friends. In the primary experiment, `retire_inactive_pairs` ran after the daily encounters. Ordinary ties went dormant after 30 days without contact. A subsequent meeting restarted the relationship as an acquaintance. There was no negative feedback. A second set of worlds retained all ties to test dependence on the inactivity rule.

Every seventh day, we froze the network and the current preferences after encounters. With probability q, each resident sampled a current friend uniformly and copied that friend's preference. Residents who had no friends or skipped the draw kept their preference. All changes took effect simultaneously. We used q values of 0, 0.25 and 0.50. The feedback schedule and copying rule were experimental additions to the existing friendship functions. The study used no language model to judge whether a resident found an opinion persuasive.

## Contrasts and reference population

Two selection conditions, three copying probabilities and two expiry rules were crossed with seeds 0 to 63, producing 768 worlds. Matched worlds shared the order of meetings, uniform draws for encounter feedback and two weekly draws per resident. Residents without friends consumed both draws. A shared quantile selected a position in a sorted list of friends. This kept the sampling scheme fixed while allowing a different person to occupy that position.

We defined H as the fraction of friendships with matching preferences after the last weekly update, counting each reciprocal edge once. If k residents had the first preference, two distinct residents sampled uniformly would agree with probability B = 1 − 2k(24 − k)/(24 × 23). Our outcome X = H − B measures excess agreement relative to the current population. This reference preserves category counts but leaves individual degrees unconstrained. We also evaluated the same final links using the initial preferences of their endpoints, yielding H0. Each world carried equal weight. We averaged within-seed contrasts and divided their sample standard deviation by eight to obtain the Monte Carlo standard error.

## Selection changes the sign of the copying effect

**Table 1. Final networks with tie expiry. Each cell averages 64 worlds. The four agreement measures are percentages.**

| Selection | q | Edges | H | B | X | H0 |
|---|---:|---:|---:|---:|---:|---:|
| Off | 0 | 61.27 | 47.66 | 47.83 | −0.16 | 47.66 |
| Off | 0.25 | 61.27 | 60.42 | 55.91 | 4.51 | 47.66 |
| Off | 0.50 | 61.27 | 65.79 | 61.20 | 4.58 | 47.66 |
| On | 0 | 57.06 | 78.39 | 47.83 | 30.56 | 78.39 |
| On | 0.25 | 57.92 | 70.45 | 50.53 | 19.92 | 68.84 |
| On | 0.50 | 58.81 | 67.26 | 57.13 | 10.13 | 64.27 |

Without selection, preferences had no route back to encounter quality. The three matched copying conditions therefore produced identical friendship lists within every seed. Raising q from 0 to 0.25 increased X by 4.67 percentage points on average, with a standard error of 0.96 points. The increase occurred in 49 of 64 pairs. Doubling q again raised H by about 5.37 points but added only about 0.08 points to X. Two people drawn from the whole population had also become more likely to agree.

With selection, raising q from 0 to 0.25 reduced X by 10.65 points, with a standard error of 0.98 points. Only three paired differences were positive. The difference between the two copying effects was −15.32 points, with a standard error of 1.17 points. Unadjusted H showed the same reversal. With expiry disabled, X rose from 0.33% to 3.59% without selection and fell from 32.72% to 17.53% with selection. The reversal thus survived removal of the 30-day threshold.

## Scoring the same friendships twice

When selection was active and q was 0.25, final friends agreed in 68.84% of cases using their initial preferences and 70.45% using current preferences. At fixed final membership, the later labels yielded about 1.61 points more agreement. Yet in the matched world without copying, 78.39% of final friends shared their initial preferences. Adding the change in initial similarity across networks to the change in labels within the final network recovers the total decline in H of about 7.94 points.

This accounting identity has a specific limitation. Copying had already influenced which pairs qualified for the final network. Holding that network fixed cannot identify the direct causal effect of a copying event. The calculation does rule out a simple interpretation of falling aggregate agreement. The final pairs need not have become less alike. A single copying event targets one edge, the outcome covers every edge and the selection rule changes which edges enter the calculation.

## Discussion and conclusion

Adjusting for population composition removes some global convergence but leaves scope for changes in the preferences of highly connected residents. A degree-preserving rewiring reference would address a different question. Freezing the graph midway and then randomizing access to copying would help separate degree composition from changes in membership. Binary preferences, uniform encounters, a fixed feedback differential and synchronous updating all restrict generalization. Shared activities, opinion strength and deliberate avoidance would require separate interventions.

A useful record for artificial societies would include both preferences just before each promotion to friendship, the identity of the copied friend and the other friends exposed to the change. In this controlled system, even the direction of the observed association between copying and final similarity depended on the feedback rule.

## Data and reproducibility

The accompanying `network.csv` records the seed, rule settings, edge count, both agreement scores, chance reference and number of realized preference changes. The supplement `study06.py` uses a separate Python random generator for each world and calls `gaworld/social/friendships.py`. Group by expiry, selection and copying probability, subtract within seed and average the 64 differences. Percentages in the table were rounded independently.

## References

[1] McPherson M, Smith-Lovin L, Cook JM. 2001. [Birds of a feather: Homophily in social networks](https://doi.org/10.1146/annurev.soc.27.1.415). Annual Review of Sociology 27, 415–444.

[2] Kossinets G, Watts DJ. 2009. [Origins of homophily in an evolving social network](https://doi.org/10.1086/599247). American Journal of Sociology 115, 405–450.

[3] Shalizi CR, Thomas AC. 2011. [Homophily and contagion are generically confounded in observational social network studies](https://doi.org/10.1177/0049124111404820). Sociological Methods & Research 40, 211–239.

[4] Steglich C, Snijders TAB, Pearson M. 2010. [Dynamic networks and behavior: Separating selection from influence](https://doi.org/10.1111/j.1467-9531.2010.01225.x). Sociological Methodology 40, 329–393.
