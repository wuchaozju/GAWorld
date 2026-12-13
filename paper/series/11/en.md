# Three reports, how many sources? Identifying repeated evidence when provenance labels degrade in GAWorld

## Abstract

Can recipients distinguish independent corroboration from repeated copies after several forwards? We audited one GAWorld pilot with 12 language model decisions. Three of five messages supported the same destination. When those three reports were independent, the model assigned the majority destination 75% probability with or without labels. When the three shared an origin, labeling reduced the reported probability from 75% to 25%. Without labels, the two cases gave recipients identical text. Any estimator relying only on that text incurs at least 25 percentage points of mean absolute error against a full-provenance benchmark when the two structures receive equal weight. We then derived losses when forwarding drops source identifiers or mistakenly merges independent reports. In one worked example, the advantage of labeling changed sign between the first and fifth hops. The pilot covers one ordering. The path analysis provides predictions for a diffusion experiment and remains untested on real networks.

**Keywords** provenance, correlation neglect, double counting, rumor diffusion, probability judgment

## Introduction

A resident sees the same station announcement in three group chats. Agreement carries considerable weight if three moderators independently checked the station. If all three forwarded the same screenshot, the number of moderators adds little evidence. The recipient needs to know how many original observations produced the messages.

Repeated information has been studied at several levels. Opinion formation models characterize the network consequences of overlooking overlap among reports [1]. Psychological experiments show how repetition by one speaker can change estimates of how widely an opinion is held [2]. Experiments on correlation neglect examine how participants incorporate signals with shared components into their beliefs [3]. Network learning experiments compare how well different updating rules explain behaviour under a given information structure [4]. Applying these questions to language models requires checking whether the input distinguishes the underlying sources. When different worlds generate identical prompts, a discrepancy between an answer and its benchmark may originate in the supply of information.

We address the problem in three steps. We audit the evidence visible to the model in a fixed-order trial, derive a lower bound on error without provenance and analyse two failures of source labeling. Forwarding can erase the original identifier, and unrelated observations can be merged under a common identifier.

## Language model pilot

### Conditions and scoring

A parcel is equally likely to arrive at station A or B. Each independent source reports the correct destination with probability 0.75 and otherwise reports the other station. Sources are independent conditional on the true destination. Copies preserve the original judgment exactly. We hold the report order at B, A, A, A, B. The two reports of B have distinct origins independent of the A sources. Crossing the origins of the A reports with disclosure of source labels gives four conditions.

Each independent A report multiplies the odds of A against B by three. A B report divides them by three. An advantage of one independent report gives A a benchmark probability of 75%. If all three A reports come from one source, A trails by one independent report and its benchmark falls to 25%. These calculations follow the stipulated signal model. The case fixes the pattern of messages and does not observe a realized parcel destination. We can therefore score deviation from a benchmark but cannot estimate calibration against delivery outcomes.

### Record audit

The local archive records seed 42, three numbered seats and four conditions. Each seat selected a probability for station A from 0%, 25%, 50%, 75% and 100%, and supplied a short public explanation. The ChatGPT subscription backend returned no precise model version or generation settings. The archive records that model fallback was disabled. We extracted visible observations and action codes, excluded bookkeeping entries with seat number zero and compared the question text across the two masked conditions for each seat. The text matched for all three.

**Table 1. Responses to the same ordered sequence of messages**

| A reports | Visible labels | Reference for A | Three responses |
|---|---|---:|---|
| Independent | Masked | 75% | 75%, 75%, 75% |
| Independent | D C A B E | 75% | 75%, 75%, 75% |
| Copied | Masked | 25% | 75%, 75%, 75% |
| Copied | D C C C E | 25% | 25%, 25%, 25% |

Letters in the label column denote source identifiers at each of the five message positions. All public explanations under masking invoked independence as an assumption. The change after disclosure in the copied condition minus the change in the independent condition was −50 percentage points. This contrast describes one response to source markers. Three seats processing one case provide no estimate of variation across cases. The derivations below do not require treating the 12 calls as independent observations.

## A lower bound under masking

Let x denote the probability assigned to A upon reading the masked prompt. With equal evaluation weights on the two source structures, mean absolute error is half the sum of the distances from x to 0.75 and 0.25. By the triangle inequality, the sum is at least 0.50. Every answer from 0.25 to 0.75 achieves the lower bound of 0.25. Randomization cannot lower it because each draw of x satisfies the same inequality.

Always reporting 75% therefore yields the same mean absolute error as always reporting 50%. Their worst-case errors are 50 and 25 percentage points, respectively. Under squared loss, the corresponding means are 0.125 and 0.0625. The scoring rule determines whether an evaluation rewards caution when provenance is unknown. Equal weighting is a property of this evaluation. Estimating the frequency of copying in a deployed system would require separate data.

## When labels lose their advantage along a path

Suppose the recipient sees the first A report directly and receives two further reports after d transmissions each. For copies, each hop preserves the original identifier with probability s. A lost identifier cannot be recovered. Each path thus retains the original with probability r equal to s raised to the power d. A lost label is replaced by a unique new identifier. If the three A reports are independent, each of the two additional reports instead has probability f of being mislabeled with the first source identifier. Both B identifiers are always accurate. The recipient trusts the labels and counts each visible source once.

Let K be the number of additional reports that carry the first identifier. For K equal to zero, one or two, the visible margins in independent sources are one, zero and minus one. The corresponding probabilities of A are 0.75, 0.50 and 0.25. Mean absolute error is therefore 0.5 × (1 − r) for copies and 0.5f for independent reports. Let w denote the share of copied cases among cases with the observed three-to-two split. Counting every message yields error 0.5w. Counting labels yields 0.5 × [w(1 − r) + (1 − w)f]. For positive r + f, labeling strictly improves on counting messages when w exceeds f divided by (r + f).

**Table 2. Expected error as the forwarding path grows**

| Hops | Retention | Label error | Count error | Break-even share |
|---:|---:|---:|---:|---:|
| 1 | 80.00% | 6.00 | 10.00 | 11.11% |
| 2 | 64.00% | 7.60 | 10.00 | 13.51% |
| 3 | 51.20% | 8.88 | 10.00 | 16.34% |
| 4 | 40.96% | 9.90 | 10.00 | 19.62% |
| 5 | 32.77% | 10.72 | 10.00 | 23.38% |

Table 2 uses per-hop retention s of 0.80, false merging f of 0.10 and a copy share w of 0.20. Both error columns are in percentage points. At the fifth hop, the remaining correction of genuine copies is too small to offset the loss from merging independent evidence. If f is zero, losing labels can only erode the benefit. Within this model it cannot make counting labels worse than counting messages.

Two forwarding paths can share an upstream link. The mean absolute error depends only on the expectation of K, so dependence between paths leaves that mean unchanged at fixed marginals. But the probability that both copies lose their labels changes. At the third hop it is 23.81% for independent paths and 48.80% if the two labels are always preserved or lost together. Complete loss of provenance can more than double at the same average error.

## Discussion and testable predictions

The analysis separates missing information from recipients' use of available information. The 50-point change in the pilot is consistent with correct deduplication after disclosure. The fixed numbers, symmetric response options and simple letter codes may also support direct pattern matching. Without varying source reliability, answer order or phrasing, the decision process remains unresolved.

The GAWorld rumor module records who forwarded a message and how it reached a recipient. A follow-up could freeze a synthetic diffusion tree and show the same receiving seat the latest sender, the original observer or a deliberately perturbed origin. Across trees, the design could reverse the majority, randomize message order and include semantically similar reports from independent observers. For each tree, investigators could measure deviation from the full-provenance benchmark, complete false merges and subsequent forwarding. If paraphrasing alone substantially changes judgments while source labels stay fixed, counting identifiers would be an inadequate behavioural model. The archive contains no such diffusion trial, and the current analysis cannot estimate propagation speed in a population.

## Conclusion

Concealing provenance can make opposing structures of evidence indistinguishable in text. The benefit of labels depends on the share of genuine copies, how far an identifier survives and how often distinct sources are merged. Measuring identifiability, average loss and severe errors separately helps locate failures in transmission and in the recipient's judgment.

## Data and reproducibility

The pilot is `gov-bad4fcf1a49946af80179d67` under `output/research/governance/`. The task is implemented by `_correlation` in `gaworld/research/governance/cognition.py`. The diffusion module is `gaworld/apps/rumor_api.py`. The accompanying `pilot.csv` contains 12 responses and SHA-256 digests of the visible question text. The file `sensitivity.csv` enumerates the four possible assignments of the two secondary labels for 135 parameter settings. Path retention and false merging are analytical assumptions introduced here. They were not estimated from live model calls.

## References

[1] DeMarzo PM, Vayanos D, Zwiebel J. 2003. [Persuasion bias, social influence, and unidimensional opinions](https://doi.org/10.1162/00335530360698469). Quarterly Journal of Economics 118, 909–968.

[2] Weaver K, Garcia SM, Schwarz N, Miller DT. 2007. [Inferring the popularity of an opinion from its familiarity: A repetitive voice can sound like a chorus](https://doi.org/10.1037/0022-3514.92.5.821). Journal of Personality and Social Psychology 92, 821–833.

[3] Enke B, Zimmermann F. 2019. [Correlation neglect in belief formation](https://doi.org/10.1093/restud/rdx081). Review of Economic Studies 86, 313–332.

[4] Chandrasekhar AG, Larreguy H, Xandri JP. 2020. [Testing models of social learning on networks: Evidence from two experiments](https://doi.org/10.3982/ECTA14407). Econometrica 88, 1–32.
