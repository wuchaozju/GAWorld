# Who loses eligibility when a training offer comes a year earlier?

## Abstract

An earlier training offer can mean an extra year of payments. It can also put the eligibility check ahead of a much-needed cash inflow. We generated 100 fixed profiles with GAWorld’s personality functions and enumerated all 720 orders of six events in an annual model. For each profile, we swapped the offer with one adjacent event, holding all other years fixed. With a single check and a reserve requirement of 0.8, moving the offer ahead of job loss raised the mean year-ten balance by 1.184 units. Moving it ahead of a windfall lowered the balance by 0.466 units. In the latter comparison, 4,000 pairs gained one year of payments and 4,276 lost eligibility, forfeiting an average of 6.88 years of payments each. We then allowed one reassessment after rejection. Holding the interval from offer to first payment fixed after a successful reassessment, we moved the check from the start to the end of the following year. The shortfall fell from 0.473 to 0.015 units. The model shows when the effect of event order reverses, depending on which cash flows the check captures. Estimating the impact of actual training programmes requires independent data.

**Keywords** life course, event order, eligibility threshold, cumulative advantage, counterfactual simulation

## One offer, two outcomes

A simulated resident loses a job in year one and ends the year with a balance of just 0.012 units. When a training offer arrives in year two, the resident falls short of the 0.8 reserve requirement. A windfall arrives in year three, after enrolment has closed. Swap the events in years two and three, and the balance at assessment rises to 1.024 units. The resident qualifies immediately. The two histories end year ten with balances of 0.772 and 2.532, a gap worth eight years of training payments. A checklist recording job loss, a training offer and an income shock would leave the two histories indistinguishable.

Life-course research connects the timing of events to their context [1]. Theories of cumulative advantage ask how differences in resources shape later opportunities [2,3]. Experiments in parallel social worlds compare histories that share a starting point [4], while sequence analysis considers entire sequences of events [5]. We examine sensitivity to event order over a finite horizon. A gap at year ten alone cannot establish permanent lock-in [6].

Comparing early and late recipients of an offer also changes which events can precede the assessment. Drawing on designs that assign permutations as treatments [7], we narrow the comparison to one adjacent swap. When the offer moves forward by a year, which event moves behind it? We derive the sign of the balance difference under a single assessment, vary the timing of reassessment and the duration of payments, then examine how the annual payment affects the share of variance attributed to event order.

## Constructing counterfactual histories

### Fixed profiles and annual rules

We generated 100 Big Five profiles with GAWorld’s `prior_traits` using seed 1313. We drew Gaussian variables with an identity correlation matrix, clipped the scores, restandardised each dimension within the sample and clipped the scores again. The function `trait_modifier` supplied a saving propensity d and a social contact coefficient s, while `style_fit` supplied a propensity b to advance a task. We set all residual ratios to zero. Profiles enter the annual equations only through these three quantities. The annual model runs independently of language models and GAWorld’s city simulation.

Each resident experiences one event per year for six years. A training offer E, job loss U, a windfall W, the start of a stable relationship R, social exclusion I and a move M each occur once. No new events occur in years seven through ten. The baseline design weights all 720 orders equally per resident, yielding 72,000 histories. An earlier analysis used seed 913 to select ten sequences and their reversals. The full enumeration includes all 2,000 of those histories. We designed the adjacent swaps and parameter analyses after that initial study.

The balance starts at 1 and can fall below zero. Annual net saving is g = 0.4(d − 1). The event cash flow X is +1 in the year of W, −1 for U, −0.35 for M and zero in all other years. The only eligibility check takes place at the start of the offer year e. A balance at or above h = 0.8 confers eligibility Q. Training is free and participation automatic. Payments of r = 0.22 units per year begin that same year. With N denoting the number of years paid, the year-ten balance follows directly.

$$
Q=\mathbf{1}\!\left\{1+(e-1)g+\sum_{t<e}X_t\geq h\right\},\qquad
N=(11-e)Q,\qquad C_{10}=0.65+10g+rN .
$$

The constant 0.65 combines the initial balance and the three cash flows. Support, stress and the action indicator do not feed back into the balance. For any two histories of one profile, the year-ten balance difference therefore equals the annual payment times the difference in years paid. This identity provides an independent check on the annual updates.

### When an adjacent swap changes the outcome

For any event X, consider two adjacent years starting in year k. We compare the offer first (EX) with the offer second (XE), holding the resident and all preceding and subsequent events fixed. We always subtract the outcome under XE from that under EX. Each of five starting positions allows 24 orders of the remaining events, giving 12,000 pairs per swap type and 60,000 across the five types involving training. Because comparisons share profiles and histories, we report means and counts for this finite set.

Let B denote the balance at the start of the two years and x the cash flow from the event exchanged with the offer. The earlier check uses B and the later check uses B + g + x. If both histories qualify, moving the offer forward adds r. If only the earlier offer qualifies, the gain is (11 − k)r. If only the later offer qualifies, the loss is (10 − k)r. If neither qualifies, the difference is zero. This accounting of paired outcomes requires no statistical mediation assumptions.

In this cohort, g ranges from −0.04373 to +0.04621. Job loss lowers the balance available at assessment, so moving the offer ahead of job loss cannot cost anyone eligibility. A windfall raises that balance, so moving the offer ahead of a windfall cannot make anyone newly eligible.

A resident loses eligibility when the offer precedes a windfall exactly when h − 1 − g ≤ B < h. Moving the offer ahead of job loss confers eligibility exactly when h ≤ B < h + 1 − g. Let the two Q indicators refer to the earlier and later checks. The balance difference is

$$
\Delta C_{10}=r\big[(11-k)Q_{\rm early}-(10-k)Q_{\rm late}\big].
$$

For the windfall comparison, let A count pairs that qualify in both orders and L denote total years paid across pairs that qualify only with the later offer. For any positive r, **moving the offer forward lowers the mean balance if and only if L exceeds A**. Individual histories determine which pairs cross the threshold and how many years of payments they lose.

## When lost eligibility outweighs an extra year of payments

**Table 1. Moving the offer ahead of an adjacent event. Each row contains 12,000 pairs. The contributions of an extra year of payments and a change in eligibility are measured in year-ten balance units and averaged over all pairs.**

| Event | Both | Early only | Late only | Neither | Extra year | Eligibility | Total |
|---|---:|---:|---:|---:|---:|---:|---:|
| Job loss U | 2,276 | 7,724 | 0 | 2,000 | +0.042 | +1.142 | +1.184 |
| Windfall W | 4,000 | 0 | 4,276 | 3,724 | +0.073 | −0.539 | −0.466 |
| Relationship R | 6,072 | 0 | 186 | 5,742 | +0.111 | −0.017 | +0.094 |
| Exclusion I | 6,072 | 0 | 186 | 5,742 | +0.111 | −0.017 | +0.094 |
| Move M | 2,276 | 7,724 | 0 | 2,000 | +0.042 | +1.142 | +1.184 |

Moving the offer ahead of job loss raised the eligibility rate by 64.37 percentage points. The 7,724 pairs that gained eligibility added 62,308 years of payments. Moving the offer ahead of a windfall reduced eligibility by 35.63 percentage points. Here A was 4,000 and L was 29,416, a net loss of 25,416 years. Multiplying the signed change by 0.22 and dividing by 12,000 gives −0.46596. Although similar numbers of pairs gained and lost, each loss of eligibility cost an average of 6.88 years of payments, driving the mean well below zero.

![Figure 1](fig1-en.png)

**Figure 1. The balance difference varies with the position of the two adjacent years. Each point represents 2,400 pairs covering 100 profiles and 24 orders of the remaining events. Positive values indicate a higher year-ten balance when the training offer comes first.**

When the offer and windfall occupied the first two years, the initial balance was sufficient and every pair gained 0.22. Of the 2,400 pairs with the events in years three and four, 1,600 qualified only if the windfall came first. The mean difference fell to −0.990. Even when the other event has no direct cash flow, waiting a year adds another increment g. For R and I, this increment allowed 186 pairs in each comparison to qualify only with the later offer. Job loss and moving produced the same mean difference in this cohort despite their different cash flows.

The ten other swaps preserve the offer date and the set of preceding events. As the closed form predicts, all 120,000 pairs had zero balance differences. This check applies only to balances. Swapping relationship formation and social exclusion, for instance, can still change the timing of support and stress. For each seed from 1314 through 1333, we drew 100 fresh profiles. Cohort means ranged from +1.173 to +1.195 for job loss and from −0.477 to −0.455 for the windfall. These ranges reflect only sampling variation under the same personality distribution.

## Does reassessment take place before or after the windfall?

Whether a second application offsets an early rejection depends on which day’s balance counts. Let e be the offer year. After an initial rejection, we allow one reassessment the next year, two in successive years, or annual checks through year ten. Each check uses the opening balance and payments begin on qualification. We then isolate the timing of the check by fixing both the number of reassessments and the start of payments relative to the offer.

**Table 2. Mean balance differences when the training offer moves forward by one year under alternative assessment and payment rules. The final column gives the change in eligibility for the windfall swap in percentage points.**

| Rule | Job loss | Windfall | Eligibility (pp) |
|---|---:|---:|---:|
| Single check | +1.18404 | −0.46596 | −35.63 |
| No threshold | +0.22000 | +0.22000 | 0.00 |
| One reassessment next year | +1.17524 | −0.47476 | −36.48 |
| Two annual reassessments | +1.01724 | −0.01643 | −1.48 |
| Annual reassessment | +0.90992 | −0.00638 | −0.15 |
| Single check, three-year payment cap | +0.42482 | −0.23518 | −35.63 |
| Start of next year, pay from third year | +1.17711 | −0.47289 | −36.48 |
| End of next year, pay from third year | +1.01746 | −0.01456 | −1.48 |

In the last two rows of Table 2, residents who pass the initial check still receive payments immediately. Those who fail get one reassessment. If they pass, payments begin in year e + 2. This date is fixed relative to each offer, and the two offer dates remain one year apart. When training precedes the windfall, a check at the start of year e + 1 misses that year’s inflow. A year-end check captures it. Moving the check alone reduced the number of pairs that qualified only with the later offer from 4,378 to 178.

With annual reassessment, the mean difference for the windfall swap was close to zero. Balances rose in 4,000 pairs, fell in 4,258 and stayed the same in 3,742. The small mean conceals offsetting changes. Under a three-year payment cap, every pair that qualified in both orders received all three payments in each. The gain from an extra year disappeared, while losses from reduced eligibility remained.

## The variance share depends on the outcome and the annual payment

The fully crossed design weights profiles and orders independently and equally. For each order, we average outcome Y across profiles. Dividing the variance of these means by total variance gives the share attributable to the main effect of order. Reversing the two dimensions gives the profile share. The remainder is the interaction. The total effect of order includes this interaction and equals the average within-profile variance across orders divided by total variance [8]. Each cell contains one deterministic value, leaving no separate estimate of random error.

**Table 3. Shares of year-ten outcome variance across all orders (%). Total effects use unrounded components.**

| Outcome | Profile | Order | Interaction | Total order effect |
|---|---:|---:|---:|---:|
| Training eligibility | 1.29 | 93.21 | 5.49 | 98.71 |
| Balance | 6.82 | 91.35 | 1.82 | 93.18 |
| Social support | 71.28 | 28.72 | 0.00 | 28.72 |
| Stress | 46.32 | 15.24 | 38.44 | 53.68 |
| Welfare index | 28.46 | 63.22 | 8.32 | 71.54 |
| Advance task | 69.33 | 7.97 | 22.70 | 30.67 |

All 100 profiles qualified in some orders and failed in others. The action indicator varied across orders for only 37 profiles. Reporting just the 7.97% main effect would miss how differently individual profiles respond to order. In the earlier sample of 20 orders, the main effect of order accounted for 89.63% of balance variance and 7.87% of action variance, close to the full enumeration. This comparison checks how well the earlier sample covered the permutations.

Under a single assessment, no training payments precede the check, so changing r leaves N unchanged. Let P = 10g and let the overbar denote the mean across profiles for a given order. The main effect of order as a share of balance variance is

$$
S_{\rm order}(r)=
\frac{r^2\,\mathrm{Var}(\overline N)}{\mathrm{Var}(P)+2r\,\mathrm{Cov}(P,N)+r^2\,\mathrm{Var}(N)} .
$$

![Figure 2](fig2-en.png)

**Figure 2. Annual training payments and the share of balance variance attributable to the main effect of event order. The threshold, profiles and orders remain fixed. The curve uses finite-population variances and covariance.**

When r is zero, balances are independent of order. Raising r from 0.050 to 0.055 increases the share attributable to order from 47.36% to 51.83%. Setting the expression above equal to one half gives a positive root of 0.052892. The 91.35% share is specific to the baseline payment assumption. It cannot establish the general importance of life events relative to personality. For any positive r, however, the signs of the job loss and windfall comparisons remain unchanged under a single assessment.

## Discussion

The model separates two questions. The offer date and payment duration determine whether a resident can gain an extra year of payments. The balance history before assessment determines whether the resident receives any payments at all. Even with a common payment schedule, the outcome of a single reassessment can depend on whether it captures an inflow. Researchers studying actual programmes could record the offer date, the cutoff for measuring reserves, the reassessment date and the first payment date separately. They could then test whether eligibility changes around the date income arrives as the mechanism predicts.

The equations set the limits of these conclusions. Each event occurs once in the first six years, with all orders equally weighted. We do not estimate real-world event frequencies. Residents cannot borrow to meet the threshold, decline training or alter their risk of job loss. Once acquired, eligibility persists. If we equalise balances, support and stress at the end of year six while preserving eligibility, histories of the same resident that differ in eligibility must end year ten exactly 4 × 0.22 = 0.88 units apart. Equalising eligibility as well makes the paths coincide, providing a check on the implementation. Eligibility duration, training costs and behavioural responses to training all require separate empirical estimates.

## Auxiliary states and replication

Let H clip its argument to the interval from 0 to 1. Subscripted event letters indicate whether the event occurs in that year. Support S and stress T start at 0.5 and 0.3, respectively. Each year, we update the balance first, followed by support and stress in that order.

$$
\begin{aligned}
S_t &= H[0.5+0.8(S_{t-1}-0.5)+0.20(s-1)+0.32R_t-0.26I_t-0.16M_t],\\
T_t &= H[0.3+0.65(T_{t-1}-0.3)+0.15\,\mathbf{1}\{C_t<0.5\}+0.12(0.5-S_t)+0.20U_t+0.14I_t].
\end{aligned}
$$

The welfare index is H[0.5 + 0.08(C − 1) + 0.3(S − 0.5) − 0.4(T − 0.3)]. When b + 0.22Q + 0.16(S − 0.5) − 0.5(T − 0.3) exceeds 0, the action indicator equals 1. Otherwise it equals 0. This indicator records the output of a rule. We observe no actual behaviour.

The accompanying `profiles.csv` supplies the three inputs for each cohort. The script `adjacent.py` updates histories year by year, while `verify.py` independently checks 65 pooled and 325 year-specific balance comparisons by inserting adjacent event pairs as blocks. The script `returns.py` reconstructs the opening example, the years paid and the variance curve. The script `pilot.py` reconstructs the 20-order pilot. All four scripts run offline using synthetic inputs.

## References

[1] Elder GH Jr. 1998. [The life course as developmental theory](https://doi.org/10.1111/j.1467-8624.1998.tb06128.x). Child Development 69, 1–12.

[2] DiPrete TA, Eirich GM. 2006. [Cumulative advantage as a mechanism for inequality: A review of theoretical and empirical developments](https://doi.org/10.1146/annurev.soc.32.061604.123127). Annual Review of Sociology 32, 271–297.

[3] Dannefer D. 2003. [Cumulative advantage/disadvantage and the life course: Cross-fertilizing age and social science theory](https://doi.org/10.1093/geronb/58.6.S327). Journals of Gerontology Series B 58, S327–S337.

[4] Salganik MJ, Dodds PS, Watts DJ. 2006. [Experimental study of inequality and unpredictability in an artificial cultural market](https://doi.org/10.1126/science.1121066). Science 311, 854–856.

[5] Abbott A. 1995. [Sequence Analysis: New Methods for Old Ideas](https://doi.org/10.1146/annurev.so.21.080195.000521). Annual Review of Sociology 21, 93–113.

[6] Page SE. 2006. [Path Dependence](https://doi.org/10.1561/100.00000006). Quarterly Journal of Political Science 1, 87–115.

[7] Peng J, Mukerjee R, Lin DKJ. 2019. [Design of order-of-addition experiments](https://doi.org/10.1093/biomet/asz025). Biometrika 106, 683–694.

[8] Sobol’ IM. 2001. [Global sensitivity indices for nonlinear mathematical models and their Monte Carlo estimates](https://doi.org/10.1016/S0378-4754(00)00270-6). Mathematics and Computers in Simulation 55, 271–280.
