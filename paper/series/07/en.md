# When do public judgments amplify collective error? An exact analysis of sequential decisions in GAWorld

## Abstract

A public record can increase the accuracy of individual decisions while reducing the accuracy of a team vote. We identified when these objectives diverge by reconstructing 50 matched trials of the GAWorld information cascade task and enumerating all binary signal sequences for six members. When the first signal was always wrong and each subsequent signal was correct with probability 0.70, displaying prior judgments reduced mean individual accuracy by 12.04 percentage points relative to independent choice. When the first signal was also 70% reliable, the same display improved individual accuracy by 6.78 points but reduced the majority score by 1.76 points. The two outcomes broke even at first-signal reliabilities of 44.79% and 80.63%, respectively. These thresholds quantify how one equal-weight voting rule responds to an early error. Their use in evaluating autonomous agents depends on whether those agents actually adopt the rule.

**Keywords** informational cascades, collective judgment, decision order, erroneous consensus, exact enumeration

## Introduction

Six dispatchers must identify the warehouse that received a shipment. Each has a test result and may also see the conclusions of earlier dispatchers. If each sends a truck separately, the operator cares how many of the six decisions are correct. If the team sends just one truck, the outcome of a majority vote matters. Can one measure of accuracy serve both purposes?

The theory of informational cascades asks when ignoring private information can be rational for someone who acts late in a sequence [1]. Laboratory studies of sequential predictions distinguish private draws from publicly announced choices [2]. In group estimation tasks, convergence can erode some benefits of pooling judgments [3], whereas social influence in some network structures can improve collective estimates [4]. The tasks, information structures and behaviours differ across these studies. A comparison of accuracy before and after disclosure alone can leave the source of disagreement unclear. The decision rule may differ, or the analyst may have chosen a different unit of loss.

We hold behaviour fixed under a rule that can be reconstructed one vote at a time. We vary the reliability of the first signal and score both individual decisions and the final majority. A third condition displays original signals, allowing us to assess the cost of counting conclusions repeatedly. We restrict the analysis to a single binary task, without pooling scores across governance scenarios.

## Study design

### Matched reconstruction

The GAWorld cascade scenario assigns the shipment at random to one of two warehouses. In each six-seat team, the first detector reports the wrong warehouse. Each of the remaining five independently returns the correct answer with probability 0.70. Three institutions share the same environment and signal sequence. Members acting independently see only their own signal. A judgment board displays all earlier choices. A signal board displays all earlier detector readings. On either board, each visible entry and the current private signal receive one vote apiece. Members break ties in favour of their own signal. Once posted, decisions cannot be revised.

We extracted 50 offline trials with seeds 42 through 91. We reconstructed the private signals, implemented the counting rule separately and checked all 900 choices against the scenario function. Each seed defines one matched comparison. Members within a team share part of their history. The archived percentile intervals use 2,000 bootstrap samples of entire seed-level comparisons. They describe fluctuations from finite simulation and omit uncertainty about the choice of behaviour rule.

### Outcomes and enumeration

We code correct signals as one and incorrect signals as zero. Individual accuracy is the fraction of correct final choices. The team scores one for a correct majority, one-half for a tie and zero otherwise, equivalent in expectation to a fair random tie-break. We separately score the final member and count teams in which everyone is wrong. We also measure the shares of all seats where a correct signal becomes an incorrect choice or an incorrect signal becomes a correct choice. Because independent choices reproduce the signals, gains minus losses equal the net change in individual accuracy.

Fixing the first signal leaves 32 possible arrangements of the next five. A sequence with k correct draws among those five has weight 0.70 to the power k times 0.30 to the power (5 − k). We repeat the enumeration for both possible first signals and mix the conditional means using q, the probability that the first signal is correct. The 64 sequences preserve order. The same number of correct readings can produce different public histories depending on which readings come first. Enumeration removes sampling error conditional on the rule. Varying first-signal reliability, scoring the team and comparing team sizes are additional analyses of the archived design.

## Results

### Finite trials and expected performance

Across 300 decisions per arm, the independent, judgment and signal conditions produced 167, 141 and 155 correct choices, respectively. The judgment board reduced individual accuracy by 8.67 percentage points relative to independent choice. The archived paired 95% interval ranged from −15.33 to −2.66 points. Nine of the 50 trials improved, 16 deteriorated and 25 tied. In the judgment condition, 37 members abandoned a correct signal and 11 recovered from an incorrect one. The balance accounts for the loss of 26 correct decisions.

**Table 1. Exact expectations for six sequential choices, in percent**

| First correct | Display | Individual | Last | Team | All wrong |
|---|---|---:|---:|---:|---:|
| 0% | None | 58.33 | 70.00 | 68.26 | 0.24 |
| 0% | Judgments | 46.29 | 54.88 | 54.88 | 30.00 |
| 0% | Signals | 53.20 | 71.34 | 58.48 | 9.13 |
| 70% | None | 70.00 | 70.00 | 83.69 | 0.07 |
| 70% | Judgments | 76.78 | 81.93 | 81.93 | 9.00 |
| 70% | Signals | 77.36 | 83.69 | 82.81 | 2.74 |

When the first signal was always wrong, the exact mean loss from displaying judgments was 12.04 points. Displaying signals reduced the loss to 5.13 points. The last member even gained 1.34 points over independent choice. New evidence can accumulate in time for later dispatchers, but earlier dispatchers cannot recall their trucks. Evaluating only the last person would miss that cost.

### Why everyone can be wrong 30% of the time

After an incorrect first judgment, a second incorrect signal puts two votes on the wrong warehouse. A single correct reading at the third seat cannot overturn those votes. The lead grows and the same argument then applies at every subsequent seat. If the second signal is correct, the tie rule ensures that the second member is correct, precluding universal error. Thus the probability of unanimous error under public judgments is exactly (1 − q) × 0.30. For independent choices it is (1 − q) times the fifth power of 0.30. Even when all signals are equally reliable, the judgment board produces unanimous error 9% of the time, compared with 0.0729% under independence.

### Two thresholds for the same institution

In probability units, the judgment board changes individual accuracy by −0.12040 + 0.26880q and the team score by −0.13377 + 0.16590q relative to independence. The differences vanish at approximately 0.4479 and 0.8063. Between those values, disclosure helps the average member but hurts the one-off vote. At q equal to 0.70, members gain 6.776 points on average and teams lose 1.764 points. A similar disagreement occurs with raw signals, where the corresponding thresholds are 0.2875 and 0.7694.

## Sensitivity and interpretation

Keeping the first signal wrong, we changed the reliability of the next five readings to 0.60, 0.80 and 0.90. The individual losses from public judgments were 15.04, 8.11 and 3.84 points. At 0.90, the signal board yielded a small gain of about 0.18 points. Whether raw evidence compensates for a misleading start depends on the quality of subsequent readings.

The implementation also illustrates a potential confound in scaling studies. At nine members, GAWorld increases the initial run of forced errors from one to two. The recursion above then guarantees that the judgment board is wrong at every seat. Holding the team at nine and forcing only the first error yields 50.09% individual accuracy. The difference can therefore arise at fixed team size. Comparisons across sizes should disclose how many initial errors the design imposes.

All members apply the same equal weights, without discounting dependencies among public entries. Unanimous error alone provides no evidence about the motive to conform. The task also fixes signal quality and excludes revision. A follow-up could present identical sequences with revoting, sealed initial submissions or a language model free to weigh the evidence. A direct test of whether the model ignores private evidence would reverse its own signal while holding the public record fixed and measure how often the choice changes.

## Conclusion

When every member acts, the value of disclosure depends on how many independent mistakes it corrects. When the team acts once, the concentration of errors within teams also matters. For six members, exact enumeration identifies a full interval in which the two objectives rank the same institutions in opposite orders. Analysts can specify the relevant loss before a simulation and report unanimous error separately.

## Data and reproducibility

The archived trials are the `cascade` entry in `output/research/governance-review-20261213/paired.json`. The rules are in `gaworld/research/governance/cascade.py` and the adjacent `model.py`. The accompanying `paired.csv` contains reconstructed outcomes by seed and arm. The six digits after S encode the private readings in order. The file `exact.csv` gives enumerated outcomes for each setting. Read each signal string from left to right and append either the decision or the original reading after each vote. Rates in both files range from zero to one.

## References

[1] Bikhchandani S, Hirshleifer D, Welch I. 1992. [A theory of fads, fashion, custom, and cultural change as informational cascades](https://doi.org/10.1086/261849). Journal of Political Economy 100, 992–1026.

[2] Anderson LR, Holt CA. 1997. [Information cascades in the laboratory](https://ideas.repec.org/a/aea/aecrev/v87y1997i5p847-62.html). American Economic Review 87, 847–862.

[3] Lorenz J, Rauhut H, Schweitzer F, Helbing D. 2011. [How social influence can undermine the wisdom of crowd effect](https://doi.org/10.1073/pnas.1008636108). Proceedings of the National Academy of Sciences 108, 9020–9025.

[4] Becker J, Brackbill D, Centola D. 2017. [Network dynamics of social influence in the wisdom of crowds](https://doi.org/10.1073/pnas.1615978114). Proceedings of the National Academy of Sciences 114, E5070–E5076.
