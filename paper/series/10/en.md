# How memory decay affects inferences about long-term personality change in agents

## Abstract

Two simulations can span the same 52 weeks and leave an agent with very different records of its past. We ran GAWorld's memory decay function in an isolated, in-memory SQLite database. With the simulated calendar held fixed, we varied the system clock, maintenance frequency, recall timestamps and record type. Each condition began with 12 records of matched age and salience. When the clock advanced seven days per simulated week and maintenance ran weekly, all records disappeared by week 20. When the clock advanced one minute per simulated week, all records remained at week 52. Maintenance every four weeks retained three records. We applied the single retention trajectory from each condition to 100 fixed Big Five profiles. Under opposite assumptions about the influence of memory, a researcher-defined social propensity measure differed by 0, 0.4123 and 0.0588 on average at year end, respectively. No personality parameter changed. Timekeeping, memory retention and behavioural measurement therefore warrant separate checks before attributing longitudinal variation to personality development. We observed no actual agent actions in this experiment.

**Keywords** long-term memory, Big Five, simulation time, forgetting, computational reproducibility

## When does a change implicate personality?

If the same simulated resident appears more sociable in one life history than another, a natural explanation is that experience has changed the resident. Yet two runs that preserve different records can also yield different measurements from identical personality parameters. The first question in a longitudinal analysis is where the divergence arose.

Personality research distinguishes variation in a person's behavioural states from stability in the centre of the distribution of those states [1]. Evidence about mean-level trait change also draws on repeated longitudinal assessment [2]. In generative agents, storing and retrieving experiences can inform subsequent planning [3]. Some memory systems additionally use elapsed time and retrieval to regulate retention [4]. These mechanisms let researchers inspect memory and traits separately. They also make the timing of a simulation a relevant experimental condition. Other simulation settings have illustrated how temporal granularity can affect model behaviour [5].

We constructed a control with perfectly stable personality parameters. If the timescale used to maintain memory can change a social propensity measure derived from fixed traits, the measure alone cannot identify personality development. We asked which records remained available after an equal number of simulated days and how much apparent divergence these records could support when assigned opposite effects in a common measurement function.

## Model and experiment

### Simulated days, the system clock and maintenance calls

GAWorld's memory lifecycle schedules maintenance according to the simulated day. Its `decay_pass` function accepts that day as an argument. In the tested implementation, eligibility for forgetting depends on seconds elapsed between the system clock and the most recent recall timestamp, falling back to the creation timestamp for records never recalled. Scheduling a maintenance call, qualifying by age and accumulating deductions are therefore three distinct processes.

We inserted 12 equally old records in an in-memory database. Each contained only an identifying number. Initial salience took four values, 0.35, 0.55, 0.75 and 0.95, with three records at each level and a total of 7.8. After at least 30 days without retrieval, a maintenance call first checks the current value. It deletes a record at or below 0.20 and otherwise deducts 0.05. A record reaching the threshold may thus survive until the next call. Semantic memories are exempt from this decay path.

Every condition ran from week 0 through week 52. Each week represented seven simulated days, ending on day 364. We invoked the actual decay function directly and substituted a controlled clock for its system time reference. Each condition used a separate record set. No other city modules took part in maintaining those records.

**Table 1. Five maintenance schedules**

| Condition | Clock per week | Interval | First four records |
|---|---:|---:|---|
| Aligned | 7 days | 1 week | Ordinary |
| Compressed | 60 seconds | 1 week | Ordinary |
| Reminder | 7 days | 1 week | Timestamp reset every 3 weeks |
| Semantic | 7 days | 1 week | Semantic |
| Infrequent | 7 days | 4 weeks | Ordinary |

The reminder condition updated the last recall timestamp without showing residents any text. The semantic condition assigned the record type on insertion without running semantic consolidation. In both cases the first four records covered all four initial salience levels. Infrequent maintenance ran at multiples of four weeks beginning in week 4. Weekly conditions received 52 calls each and the infrequent condition received 13.

### Fixed traits and an explicit measurement assumption

We drew Big Five parameters for profiles numbered 1 to 100 with `prior_traits`, seed 1213 and population rescaling. We set the residual ratio of `style_fit` to zero. Each resident's baseline score s was the social style score minus the avoidant style score. The social term uses extraversion and agreeableness. The avoidant term uses conscientiousness and neuroticism. Openness does not enter either term directly. We held s and all five traits fixed throughout.

Let m denote current total salience divided by 7.8. We considered two limiting assumptions under which all retained memory encourages or discourages social engagement. The corresponding measures were logistic(s + gm) and logistic(s − gm), where logistic(x) = 1 / (1 + exp(−x)). The main gain g was 0.90, with 0.45 and 1.35 used for sensitivity checks. We recorded the difference between the population means and the number of profiles for which the positive measure reached at least 0.5 while the negative measure remained below 0.5.

The signs, gain and transformation were imposed by the researchers. The numerical record identifiers carried no emotional content. We ran one memory trajectory per condition and applied the same weekly m to 100 fixed baselines. Five schedules, 53 observations and three gains produced 795 aggregate rows. These deterministic calculations do not yield 795 independent samples, and the 100 profiles had no independently evolving memory histories. We report numerical contrasts and precision checks without population significance tests.

## Results

### Retention ranged from zero to all records after the same simulated year

In the aligned condition, only 28 days had passed by week 4, short of the age threshold. The first deduction occurred in week 5. Nine records remained at week 8 with 63.46% of initial salience. At week 12 there were still nine records, now with 40.38% of initial salience. All were gone by week 20. In the compressed condition only 52 minutes had elapsed on the system clock by week 52. None of the 52 checks found an eligible record.

**Table 2. Memory retention and measurement at week 52 with gain 0.90**

| Condition | Records | Retention m | Mean gap | Threshold crossings |
|---|---:|---:|---:|---:|
| Aligned | 0 | 0.0000 | 0.0000 | 0 |
| Compressed | 12 | 1.0000 | 0.4123 | 100 |
| Reminder | 4 | 0.3333 | 0.1449 | 61 |
| Semantic | 4 | 0.3333 | 0.1449 | 61 |
| Infrequent | 3 | 0.1346 | 0.0588 | 28 |

The infrequent and aligned conditions experienced the same elapsed clock time. The first infrequent call fell on day 28, so only 12 further calls could deduct salience. Three records starting at 0.95 retained 0.35 apiece, or 1.05 in total. The reminder and semantic conditions yielded identical weekly aggregate trajectories. One kept the time since recall under 30 days for four records. The other excluded those records from decay. Retention alone cannot distinguish the mechanisms.

### Longitudinal measures diverged despite fixed personality

The aligned mean gap between the two measures declined from 0.4123 at baseline to 0.2710 in week 8 and 0.1750 in week 12. By week 20 both means equalled 0.4996. To examine more than the endpoint, we computed the arithmetic mean of weekly gaps from weeks 1 to 52, excluding baseline. These averages were 0.0840 for aligned time, 0.4123 for compressed time, 0.1992 for reminders, 0.1992 for semantic records, and 0.2513 for infrequent maintenance. The infrequent schedule had a smaller final gap than reminders but a larger annual average because longer intervals preserved more ordinary records early in the year.

Increasing the gain from 0.45 to 0.90 and 1.35 yielded year-end gaps of 0.0728, 0.1449 and 0.2155 for semantic records. The magnitude therefore depends on the measurement assumption. Although means and threshold counts changed, the ranking of profiles remained constant within each direction. Adding or subtracting the same quantity for every profile and applying a strictly increasing function preserves the original order. This algebraic property provides a separate check on what the measure captures.

### Numerical precision changed deletion dates near the threshold

We repeated the maintenance calculation using exact decimal subtraction. Seven deductions of 0.05 from 0.55 yield exactly 0.20 in decimal arithmetic. The floating-point result lies slightly above the threshold. Consequently, the aligned implementation retained nine records in week 12 compared with six under exact decimal subtraction. The counts agreed again in week 13. The analogous discrepancy lasted from weeks 36 to 39 under infrequent maintenance. Precision did not affect year-end counts in any of the five conditions.

## Discussion and conclusion

Two causes of divergence can be separated. At fixed simulated dates, varying the rate of the system clock changes whether records reach the age threshold. Even with aligned clocks, varying the frequency of maintenance changes cumulative deductions. Longitudinal reports therefore need the time basis for creation and recall timestamps, the maintenance schedule actually executed and the threshold convention in addition to the number of simulated days.

The design deliberately constrains behavioural interpretation. The records carried no semantic content and never passed through retrieval ranking, attention, language-model decisions or social interaction. All profiles shared a retention curve within each condition. Crossing 0.5 only places two hypothetical measures on opposite sides of a threshold. It cannot count residents who changed their actions. Fixing personality was a control and leaves open whether longer experiences could alter traits.

A longitudinal follow-up could hold simulated events fixed while varying execution speed and maintenance frequency, then measure actual memories retrieved and actions taken. A common test environment could subsequently hide earlier memories and equalize current states while preserving each resident's trait parameters. Differences disappearing with memory access would first warrant a test of state dependence. Traceable parameter updates followed by persistent behavioural differences in common environments and unfamiliar tasks would support a more direct study of personality development. The present experiment establishes that memory maintenance schedules alone can change measurements under fixed personality.

## Data and verification

The accompanying `traces.csv` contains all 795 rows. Select records by `mode`, `week` and `gain`. The `mass` column gives relative total salience and `gap` the difference between population means. Implementation details are in `gaworld/memory/decay.py`, `gaworld/memory/lifecycle.py`, `gaworld/personality/plugin.py` and `gaworld/personality/traits.py`. Repeating the experiment in a separate process with an in-memory database produced a byte-identical CSV. The decimal check assesses sensitivity at the threshold. Table 2 retains the actual implementation's values.

## References

[1] Fleeson, W. 2001. [Toward a structure- and process-integrated view of personality: Traits as density distributions of states](https://doi.org/10.1037/0022-3514.80.6.1011). Journal of Personality and Social Psychology 80, 1011–1027.

[2] Roberts, B. W., Walton, K. E. & Viechtbauer, W. 2006. [Patterns of mean-level change in personality traits across the life course: A meta-analysis of longitudinal studies](https://doi.org/10.1037/0033-2909.132.1.1). Psychological Bulletin 132, 1–25.

[3] Park, J. S. et al. 2023. [Generative Agents: Interactive Simulacra of Human Behavior](https://doi.org/10.1145/3586183.3606763). Proceedings of UIST.

[4] Zhong, W. et al. 2024. [MemoryBank: Enhancing Large Language Models with Long-Term Memory](https://doi.org/10.1609/aaai.v38i17.29946). Proceedings of AAAI 38, 19724–19731.

[5] Huberman, B. A. & Glance, N. S. 1993. [Evolutionary games and computer simulations](https://doi.org/10.1073/pnas.90.16.7716). Proceedings of the National Academy of Sciences 90, 7716–7718.
