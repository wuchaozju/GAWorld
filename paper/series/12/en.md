# How much influence does a human vote carry? Shared errors and joint approval in human–AI committees

## Abstract

When several AI seats rely on the same signal, can replacing one of them with an independent human seat improve decisions? We adapted the GAWorld project approval task to a five-seat probability model and enumerated all 64 combinations of project status and vote correctness. Under assumed accuracies of 70% for independent human seats and 80% for AI seats, increasing human representation from two seats to three reduced majority accuracy by 2.116 percentage points when AI judgments were independent. It improved accuracy by 4.700 points when AI judgments were identical. The two configurations broke even at a conditional correlation of approximately 0.310 between AI votes. Requiring support from both types of seat reduced erroneous approvals and increased erroneous rejections. We derive the cost ratios at which this constraint pays off and specify a test with mixed teams. All numerical results come from the model. No participants were recruited and no AI performance was measured.

**Keywords** mixed governance, human–AI collaboration, common errors, voting power, institutional robustness

## Introduction

A committee of five can delegate some reviews to automated systems. If three automated seats read the same faulty test report, even two reviewers who detect the mistake cannot overturn it by majority vote. Conversely, if automated seats acquire independent evidence of high quality, replacing one may weaken the team. The number of seats stays the same while the amount of independent information changes.

Research syntheses on human–AI collaboration distinguish gains over unaided humans from gains over the stronger party working alone [1]. Experiments have examined how explanations affect complementary performance [2], and reliance on automation can depend on the task and the interface [3]. Correlation among voting errors raises a separate issue. Jury theory with correlated votes illustrates why independence matters for majority decisions [4].

We ask three questions. At fixed individual performance, when does another human seat improve the accuracy of a five-member majority? How often can a human ballot change the result? If approval requires support from humans and machines alike, do fewer mistaken approvals justify rejecting more sound projects? We first develop an exact comparison and then specify how a study with people and models could challenge the results.

## Model and outcomes

### Relationship to GAWorld

In the GAWorld checks and balances scenario, reviewers vote simultaneously on projects that are equally likely to be sound or unsound. The committee approves by strict majority. The existing scenario uses independent tests with 75% accuracy and gives a rotating chair an incentive to approve. We retain binary projects, simultaneous voting, strict majority and the convention of counting both errors over all projects. We remove the chair incentive, introduce five seats with two different signal qualities and add a joint approval requirement. All results below concern this extension. The tables exclude historical scores from the original scenario.

Let h seats represent humans (H) and 5 − h represent automated reviewers (A). Every seat follows its own test. In the baseline, conditional on project status, each H test is correct with probability 0.70, independently of other H tests and all A tests. With probability r, the A seats share a single test with accuracy 0.80. Otherwise they draw independent tests, each with accuracy 0.80. The common event is drawn afresh for each project. Marginal A accuracy remains 0.80. Two A seats are both correct with probability 0.80r + 0.64(1 − r), so the conditional correlation between their correctness indicators is exactly r. With one automated seat, changing r has no effect.

### Two institutions and three outcomes

A majority requires at least three approvals. Joint approval additionally requires at least one approving vote from each type of seat and applies only to mixed teams. We score both rules on identical votes, holding strategic responses to the rules outside the model. Let F be the share of all projects that are unsound and approved, and B the share that are sound and rejected. Accuracy equals 1 − F − B. If rejecting a sound project costs one unit and approving an unsound project costs c units, expected loss is cF + B.

To measure influence, we call a human vote pivotal when reversing that ballot alone would change the majority result. We calculate the probability that at least one H vote is pivotal on a project. In a five-seat majority, the other four votes must split two to two. This measure describes an opportunity conferred by the voting structure. It reveals little about anyone's willingness to cooperate.

### Exact computation

We enumerate 32 patterns of correct and incorrect votes under each of two project states. Each H pattern receives the product of its individual probabilities. The independent A branch also uses a product. The common branch gives mass only to all correct and all incorrect, with probabilities 0.80 and 0.20. We weight the branches by 1 − r and r, then multiply by the H probability and the project state probability of 0.5. Counting votes in each pattern and summing the weighted outcomes gives exact expectations without sampling. A sensitivity analysis allows common H tests by the same construction, with separate sharing events for the two types.

## Results

### The value of one seat depends on shared errors

**Table 1. Majority accuracy and probability of a pivotal human vote, percent**

| H seats | r = 0 | r = 0.5 | r = 1 | Pivotal at r = 0.5 |
|---:|---:|---:|---:|---:|
| 0 | 94.21 | 87.10 | 80.00 | 0.00 |
| 1 | 92.67 | 86.34 | 80.00 | 7.68 |
| 2 | 90.85 | 85.42 | 80.00 | 14.16 |
| 3 | 88.73 | 86.72 | 84.70 | 35.04 |
| 4 | 86.34 | 86.34 | 86.34 | 40.74 |
| 5 | 83.69 | 83.69 | 83.69 | 44.10 |

Accuracy is 0.90848 − 0.10848r with two H seats and 0.88732 − 0.04032r with three. Subtracting the first from the second gives −0.02116 + 0.06816r, which changes sign near r equal to 0.3104. At r equal to 0.5, the extra seat gains 1.292 percentage points in accuracy. The probability that at least one human vote is pivotal rises from 14.16% to 35.04%. Influence changes much more than accuracy.

If three automated seats always share their signal, no change to the two human ballots can break the automated majority. When only two automated seats share a signal and both are wrong, the three independent H seats can overturn the mistake only if all three are right. This happens with probability 0.70 cubed, or 34.30%. Table 1 includes other possible baselines. At a sharing coefficient of 0.5, the team with three humans still trails the all-automated team. The crossover between two and three human seats applies only to that comparison.

### Joint approval changes the balance of errors

**Table 2. Shares of all projects and expected loss at r equal to 0.5**

| H seats | Rule | False approval | False rejection | Loss at c = 3 |
|---:|---|---:|---:|---:|
| 2 | Majority | 7.288% | 7.288% | 0.29152 |
| 2 | Joint | 4.740% | 10.240% | 0.24460 |
| 3 | Majority | 6.642% | 6.642% | 0.26568 |
| 3 | Joint | 5.670% | 8.700% | 0.25710 |

With two H seats, joint approval prevents 2.548 percentage points of false approvals while adding 2.952 points of false rejections. Dividing the increase by the reduction shows that the constraint reduces expected loss when false approval costs more than about 1.159 times as much as false rejection. With three H seats the threshold rises to about 2.117. Thus joint approval reduces accuracy under equal costs for both compositions, yet lowers loss for both when false approval costs three times as much. The rule checks whether both groups support a project. It does not measure trust or the quality of deliberation.

### Sensitivity to dependence among human seats

Holding the A sharing coefficient at 0.5, we raised the H sharing coefficient from zero to 0.25. Majority accuracy fell to 84.668% with two H seats and 82.537% with three. The extra seat now had a negative effect. When reviewers use a common report, replacing an automated seat with a human one need not add independent information. The common shock here follows a specific joint distribution. Other forms of dependence can produce different voting patterns at the same pairwise correlation.

## Proposed experiment with people and models

### Assignment and intervention

Following ethics review and protocol registration, the study would recruit adult volunteers. Within each recruitment batch, participants would be shuffled and randomly assigned to prespecified teams of two or three people. Each person would join one team, with the remaining seats assigned to a fixed model version. Each team would complete ten fictional cases in separate sessions. Five cases would provide the same test result to all automated seats and five would use independent draws. Cases would be randomized to conditions and presented in random order. Each project would independently have equal chances of being sound or unsound, with separate case seeds by team. Templates would be balanced across team compositions. Human test signals would be drawn independently. Participants would know the types of teammates and the possible sharing conditions without seeing others' votes before submission.

The study would use private role briefs and simultaneous submissions from the GAWorld serious game system. Private signal delivery, randomized ordering and deterministic scoring require separate implementation and testing. Project status and votes determine the score directly, without a facilitator model judging project quality. Model version, prompts and sampling settings would be held fixed across conditions. The study would retain pseudonymous input identifiers and actions. Both people and models could depart from their tests. Correlations of assigned signals and final decisions would be reported separately because assigning a shared signal need not produce identical votes.

### Primary comparison and sample planning

Each team would supply one difference in mean majority accuracy, shared minus independent. The primary contrast is the mean difference among three-person teams minus the mean among two-person teams. The theoretical benchmark is 6.816 percentage points. The analysis would report the contrast, a 95% interval from 10,000 whole-team resamples stratified by recruitment batch and composition, and observed error correlations.

For planning, assume a between-team standard deviation of 0.25 for the within-team contrast, a minimum difference of interest of 0.07, a two-sided 5% level and 80% power. The equal-group normal approximation gives 200.23 teams per group, rounded up to 201 complete teams. Allowing for 15% team loss gives 237 teams per group, or 1,185 volunteers. The variance assumption would need checking in a separate pilot before locking the sample size for recruitment. Pilot data would be excluded from the main analysis.

A common submission window would be specified in advance. A model would never fill in a missing vote. The primary analysis would use teams completing all ten cases, with missingness by group and best- and worst-case bounds assigning missing team outcomes in opposite directions. Rescoring complete votes under joint approval would be secondary. A separate voluntary evidence-sharing task after the main cases would record unsolicited disclosure and changes of vote after dissent. These cooperation measures would be exploratory.

### Participant protections

Consent materials would describe model participation, possible errors in fictional evidence, data use and withdrawal. No real resources would be allocated and payment would be independent of approval decisions. Research records would contain pseudonymous seats, conditions, actions and necessary timing data. Contact details would be stored separately. Prompts sent to models would exclude participant identities and private free text. Withdrawal requests would be processed under the approved retention and deletion plan before analysis. Public materials would contain only aggregates and synthetic test cases without identifiers. No recruitment or participant data collection has taken place.

## Conclusion

Governance depends on how seats make mistakes together. In a five-seat model, increasing human representation by one seat can help or hurt majority decisions as the frequency of common tests changes. The value of joint approval also depends on the relative costs of the two errors. Recording evidence sources, votes, pivotal opportunities and voluntary cooperation separately would help identify where departures from the model arise.

## Data and reproducibility

The underlying scenario is `checks` in `gaworld/research/governance/institutions.py`. Simultaneous seats are implemented in `gaworld/research/serious_game.py`. The accompanying `committees.csv` contains 900 rows spanning three H accuracies, three A accuracies, five A sharing coefficients, two H sharing coefficients and ten eligible combinations of seats and rules. Each row is the weighted sum over 64 states.

## References

[1] Vaccaro M, Almaatouq A, Malone TW. 2024. [When combinations of humans and AI are useful: A systematic review and meta-analysis](https://doi.org/10.1038/s41562-024-02024-1). Nature Human Behaviour 8, 2293–2303.

[2] Bansal G, Wu T, Zhou J, et al. 2021. [Does the whole exceed its parts? The effect of AI explanations on complementary team performance](https://doi.org/10.1145/3411764.3445717). Proceedings of the 2021 CHI Conference on Human Factors in Computing Systems, article 81.

[3] Lee JD, See KA. 2004. [Trust in automation: Designing for appropriate reliance](https://doi.org/10.1518/hfes.46.1.50_30392). Human Factors 46, 50–80.

[4] Ladha KK. 1992. [The Condorcet jury theorem, free speech, and correlated votes](https://doi.org/10.2307/2111584). American Journal of Political Science 36, 617–634.
