# Offsetting errors in a simulation of digital voucher redemption in Suzhou

## Abstract

A model can reproduce the amount redeemed under a voucher programme by assigning too few claims and too much spending to each claimant. We tested this possibility in a historical GAWorld replay of the first digital renminbi voucher lottery in Suzhou. We factored the share of the budget redeemed into the share of winners claiming a voucher and the share of claimed value spent. After calibration in Shenzhen, the model overestimated redemption in Suzhou by 0.0733 percentage points. A symmetric decomposition attributed −1.5006 points to claims and +1.5739 points to conditional use. Cancellation removed 97.62% of the sum of their absolute contributions. The contributions had opposite signs in all 100 draws of the Suzhou population with calibration held fixed. At the central purchase opportunity rate, three assumptions about additional purchases gave redemption errors below 0.2 points in absolute value while implying a fourfold range of additional spending over 30 days. Settlement records permit separate checks on claims and use. Assessing the spending stimulus requires a comparable measure of purchases without the award.

**Keywords** digital vouchers, historical replay, model validation, error decomposition, counterfactual expenditure

## How many explanations fit one total?

A subsidy can reach the same level of expenditure when relatively few people claim it and spend almost every unit, or when more people claim it and leave small balances. These accounts suggest different constraints to an administrator considering simpler enrolment or a longer spending window. Pattern-oriented modelling uses several observable features to constrain individual-based models [1]. We apply that reasoning to two successive stages of a single transfer.

A further distinction concerns the purchases induced by the subsidy. Kan and colleagues studied consumer responses using survey evidence from Taiwan’s voucher programme [2]. Xing and colleagues compared spending among successful and unsuccessful applicants near a time cutoff in a digital coupon programme, and examined the timing of purchases [3]. The comparison groups and measurement windows matter in both settings. What a settlement report can establish depends on the payments in its numerator and the population in its denominator.

We ask two questions. When aggregate redemption closely matches the published settlement, how accurately does the model reproduce the claim rate and the share spent by claimants? When several behavioural assumptions fit redemption closely, do they also imply similar amounts of additional consumption?

## Historical evidence and design

The earlier Luohu programme in Shenzhen issued 50,000 awards of CNY 200. A total of 47,573 winners claimed an award and spent CNY 8,764,000 of voucher principal [4]. GAWorld used that round for calibration. Suzhou offered 100,000 awards of the same denomination at designated stores and on JD.com, from 20:00 on 11 December 2020 until the end of 27 December [5]. The settlement reported 96,614 claimants and CNY 18,968,200 in voucher expenditure [6]. Dividing by the CNY 20 million offered gives a redemption rate of 94.8410%. Principal and the redemption rate share a numerator and contribute a single aggregate check. Principal excludes bank, platform and administrative costs.

The historical exercise designated 10 December 2020 as the information cutoff for Suzhou. The parameters, code, individual ledgers and predictions were archived on 9 December 2026, followed by a score file. Checksums establish the integrity of the available files. They cannot establish a contemporaneous forecast in 2020 or exclude hindsight. We developed the decomposition and repeated-draw analyses with knowledge of the settlement.

## Ledgers and error decomposition

The background population module generated 50,000 synthetic winning identities, each with weight two. Each identity had a voucher and a control ledger sharing household and individual spending propensities and daily expenditure shocks. The protocol used annual expenditure proxies of CNY 43,112.65 in Shenzhen and CNY 35,414 in Suzhou. We set the activation probability to Shenzhen’s claim rate and fitted the probability of an eligible purchase opportunity per full day to 0.44931 during the Shenzhen spending window. The transfer retained both parameters and used Suzhou’s expenditure scale and longer validity period. The opening day counted for one sixth of a day, followed by 16 full days. A rule-based routine recorded payments in hundredths of a yuan without language-model decisions.

In the voucher arm, an activated winner could draw down the balance on an eligible purchase occasion. Let B be planned spending after deducting purchases previously brought forward, m the additional spending fraction, and b the fraction brought forward. The amount redeemed was bounded by the smaller of the balance and B / (1 − m − b), rounded down to the cent. The model counted fraction m of the amount redeemed as new purchases and brought fraction b forward, beginning repayment against planned expenditure seven days later. The central specification used m = 0.25 and b = 0.15. Survey evidence elsewhere informed the former [2]. Both are assumptions in Suzhou. Additional consumption was the difference in total purchases between ledgers, including subsidy-funded purchases, from 11 December 2020 to 9 January 2021.

Let A denote the fraction of winners claiming an award, U the principal spent divided by total claimed face value, and R = A × U the redemption rate. For each factor we calculated a difference, simulated minus observed, and the arithmetic mean of the two values. The claim contribution is the difference in A multiplied by mean U. The use contribution is the difference in U multiplied by mean A. These contributions sum exactly to the difference in R, averaging over the two possible replacement orders. We measured cancellation as one minus the absolute aggregate error divided by the sum of the absolute contributions. This fraction is undefined if both contributions vanish. The identity assigns arithmetic discrepancies without identifying the causal effect of a change in enrolment.

## Results

**Table 1. Two stages of voucher use. Rates are percentages. Errors are percentage points.**

| Measure | Simulated | Observed | Error |
|---|---:|---:|---:|
| Claims A | 95.0980 | 96.6140 | −1.5160 |
| Conditional use U | 99.8068 | 98.1649 | +1.6419 |
| Redemption R | 94.9143 | 94.8410 | +0.0733 |

Of 50,000 identities, 47,549 activated an award, 47,545 spent a positive amount and 47,161 exhausted the balance. Using transactions to identify claimants would omit four activated identities with zero expenditure. Weighted principal totalled CNY 18,982,850.24, exceeding settlement by CNY 14,650.24. Transferring Shenzhen’s 87.64% redemption rate directly would have underestimated redemption by 7.2010 percentage points. The model incorporating local expenditure and validity had the smaller aggregate error in this comparison.

The discrepancy in claims contributed −1.5006 percentage points to redemption error and conditional use contributed +1.5739 points. The unrounded contributions imply 97.62% cancellation. Substituting the observed claim rate alone would increase the aggregate error to +1.5863 points. Substituting observed conditional use alone would yield −1.4882 points. Improving the fit of either factor in isolation can therefore worsen the aggregate score. In practice, additional claimants may spend differently from existing claimants, which limits the policy interpretation of either substitution.

## Variation under fixed calibration

We retained the Shenzhen fit and behavioural parameters, then generated populations of 50,000 with consecutive integer seeds 20201211 through 20201310, including the archived draw. In all 100 runs, claims contributed negatively and use positively. The mean aggregate error was +0.0941 percentage points. The 2.5th and 97.5th percentiles across seeds were −0.0892 and +0.2892 points, with median cancellation of 96.87%. These percentiles measure Monte Carlo variation conditional on the specification. They exclude uncertainty about city selection, parameter transfer and reporting conventions.

**Table 2. Alternative assumptions at the central purchase opportunity intensity. Additional spending is simulated.**

| New fraction | Error (points) | 30-day gain (million CNY) |
|---|---:|---:|
| 0.10 | −0.1343 | 1.8941 |
| 0.25 | +0.0733 | 4.7457 |
| 0.40 | +0.1822 | 7.6018 |

Raising the additional spending fraction from 0.10 to 0.40 increased the simulated gain about fourfold. We also raised the daily probability of no eligible opportunity to the powers 0.65, 1 and 1.35 and crossed these settings with the three additional spending fractions. Across nine scenarios the gains ranged from CNY 1.8509 million to CNY 7.6070 million. These endpoints depend on the chosen assumptions and have no guaranteed coverage of the actual gain.

## Discussion and conclusion

Fixing the probability of claiming at Shenzhen’s level and extending the spending window brings redemption close to the claim rate. Once claimants have almost exhausted their balances, further purchase opportunities have little scope to raise spending from vouchers. Suzhou offered an online channel. Festival traffic and the composition of active winners may also have differed. The evidence cannot disentangle those influences. One calibration sample, one target city and a single settlement constrain generalisation.

An independent test of additional consumption would retain all winners and unsuccessful applicants in the same lottery, check the allocation procedure, adjust for actual lottery strata or assignment probabilities and compare total purchases across payment channels over the same 30 days. Restricting the comparison to claimants introduces post-assignment selection. A longer follow-up could measure whether subsequent spending declines offset early increases. Future transfers across cities could lock separate targets for claims, conditional use and incremental expenditure before results appear. In Suzhou, scoring the first two separately exposed behavioural discrepancies hidden by the aggregate.

## Data and reproducibility

The repository directory `output/research/suzhou-voucher-blind-20261209/locked/` contains the protocol, code and ledgers. We verified the SHA-256 digests of all six files in `lock.json`. We used NumPy 2.4.6, the archived Shenzhen calibration with seed 20201012 and its fitted probability of 0.44930770993232727. Reconstructing the central case with draws and paired in `gaworld.research.voucher_backtest` reproduced all three individual monetary arrays in `pairs.npz`. The accompanying `seeds.csv` contains 100 draw summaries. Multiply unweighted amounts in fen by two and divide by 100 for projected yuan.

## References

[1] Grimm V et al. 2005. [Pattern-oriented modeling of agent-based complex systems: Lessons from ecology](https://doi.org/10.1126/science.1116681). Science 310, 987–991.

[2] Kan K, Peng S-K, Wang P. 2017. [Understanding consumption behavior: Evidence from consumers’ reaction to shopping vouchers](https://doi.org/10.1257/pol.20130426). American Economic Journal: Economic Policy 9, 137–153.

[3] Xing J, Zou E, Yin Z, Wang Y, Li Z. 2020, revised 2022. [“Quick Response” economic stimulus: The effect of small-value digital coupons on spending](https://doi.org/10.3386/w27596). NBER Working Paper 27596.

[4] Cheng W. 19 October 2020. [Settlement of the Shenzhen digital renminbi voucher pilot](https://m.bjnews.com.cn/detail/160307995715797.html). Beijing News, in Chinese.

[5] He J, Chai J. 6 December 2020. [Suzhou announces CNY 20 million in digital renminbi vouchers](https://jsnews.jschina.com.cn/hxms/202012/t20201206_2683122.shtml). Modern Express via Jiangsu News, in Chinese.

[6] Pan Y. 29 December 2020. [Suzhou reports 96,614 digital voucher claimants](https://cs.com.cn/xwzx/msxf/202012/t20201229_6125740.html). Xinhua via China Securities Journal, in Chinese.
