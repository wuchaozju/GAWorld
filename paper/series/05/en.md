# Who gets a second chance at a municipal counter? Evening rebooking and access across work shifts

## Abstract

Giving applicants who leave a morning queue a second visit that evening can reduce repeat queues while changing access for those who can visit only after work. We examined a single-counter GAWorld experiment with 200 random seeds, 54 demand levels and ten daily rebooking caps. We used a further 200 seeds to test arrival patterns and deadlines. When 30 cases were released on day one, caps of zero, one and five left at least one case unfinished after three days in 113, 78 and 125 of 200 simulated worlds, respectively. A cap of one added 56 completions overall while reducing completions among day workers by eight. With new seeds the same cap reduced backlog incidence by 16.0 percentage points. When ten cases arrived on each of three days, a cap of three tied with four and five for the lowest backlog incidence at a common deadline. With three days per applicant, caps one through five each left 32 overdue cases across 28 worlds. Assessing rebooking requires an explicit definition of whose access counts and when the service clock starts.

**Keywords** municipal services, appointment scheduling, queue abandonment, shift work, paired simulation

## The allocation problem

Someone who leaves a morning queue before reaching the counter may be able to return in the evening. A return appointment might fill an idle interval or displace another person just leaving work. Both events can occur in the same service system. The average completion rate records their net effect.

Research on administrative burden distinguishes the learning, psychological and compliance costs citizens incur when dealing with government [1]. Appointment scheduling studies examine how providers allocate time given constraints on capacity, arrivals and waiting [2]. Queueing fairness measures also consider arrival order and service requirements [3]. We examine a narrower question. Which applicants would meet a deadline under ordinary walk-in service but miss it with reserved return visits? Access here means obtaining the same service within a defined interval. The experiment does not measure applicants’ experience or perceptions of fairness.

If unsuccessful morning visitors can compete for the same service time as evening arrivals, additional return appointments could first lower and then raise the probability of a backlog. We examine whether the ranking across caps persists with fresh assignments, staggered arrivals and different follow-up periods.

## Counter and time constraints

A single counter opens from 08:00 to 13:00 and from 17:00 to 20:00 daily. Each case requires 20 uninterrupted minutes. The two sessions can accommodate at most 15 and nine cases. Each applicant needs one service. A seed and resident identifier jointly determine work shift, earliest departure, one-way travel time and patience. The characteristics remain fixed across policies. The three equiprobable shifts give day workers, evening workers and flexible workers nominal availability from 17:00 to 21:00, 08:00 to 12:00 and 10:00 to 19:00, respectively. Departure becomes possible zero to 60 minutes after the start of availability. One-way travel takes ten to 35 minutes. Both draws use five-minute steps. Applicants accept a wait of 15, 30 or 45 minutes.

Each day, unfinished applicants visit the first session in which they could finish and return home on time. The counter serves walk-ins in order of arrival. A random number determined by seed, day and identifier breaks ties. Applicants abandon the queue if the earliest service start exceeds their patience or precludes a timely return home. The baseline permits one attempt daily. Under rebooking, those who abandon a morning visit can request the earliest feasible evening slot in order of return home, until the cap binds. Bookings guarantee punctual service at the same counter. Evening walk-ins use the remaining intervals in sequence.

The time constraints yield a testable bound. Evening workers must return by noon. Day workers cannot enter the morning queue. Only flexible workers can rebook. Their return deadline is 19:00 and the minimum journey home is ten minutes. Even if appointments begin at 17:00 and run consecutively, the sixth would end at 19:00, leaving no time for the return trip. The effective cap is therefore at most five despite the nine complete evening slots.

## Paired comparisons and additional tests

The archive uses the first one to 54 applicants in identifier order, releasing all cases on day one and observing three days. Each demand level combines integer seeds 48 through 247 with caps zero through nine, for 108,000 combinations. Rosters are nested and each cap uses the same people. We analyse paired seeds at fixed demand. The illustrative load of 30 was selected after examining the archive. Comparisons across loads indicate the scope of that example.

The primary outcome is the share of worlds in which at least one case misses its deadline. We also report total unfinished cases and completion rates by shift. The latter divide completions summed over seeds by all applications from that shift. Gains count applications that miss the baseline deadline but finish under the alternative. Losses count the reverse. For each seed we subtract the baseline backlog indicator from the intervention indicator. The sample standard deviation of these paired differences divided by the square root of 200 estimates the Monte Carlo standard error, conditional on the specification.

Additional tests use seeds 248 through 447 with 30 residents and caps zero through five. One condition repeats the single release. A second releases ten cases in identifier order on each of three days, all due at the end of day three. The last cohort has only one day. A third retains these releases but allows each cohort three days including its release day. Overdue applicants exit the queue and the system operates through day five. The third comparison changes both personal time allowances and total counter opening days.

## Gains and losses from one return appointment

**Table 1. Thirty applications on day one in 200 archived worlds. Pending cases are totals. Shift columns give completion rates.**

| Cap | Worlds with backlog | Pending | Day | Flexible |
|---:|---:|---:|---:|---:|
| 0 | 113 | 176 | 97.62% | 96.47% |
| 1 | 78 | 120 | 97.23% | 99.65% |
| 2 | 90 | 145 | 95.77% | 99.90% |
| 3 | 101 | 163 | 94.80% | 100.00% |
| 4 | 120 | 198 | 93.10% | 100.00% |
| 5 | 125 | 209 | 92.57% | 100.00% |

Evening workers completed 1,875 of 1,931 applications at every cap, or 97.10%. Moving from zero to one cleared 43 worlds with a baseline backlog and introduced a backlog in eight previously clear worlds. Incidence fell by 17.5 percentage points, with a paired standard error of 3.36 points. Of 2,011 flexible applications, 65 gained and one lost timely completion. Of 2,058 day-worker applications, one gained and nine lost. The two groups completed 56 additional cases overall. Counting only the net gain would conceal ten applications that now missed the deadline.

Flexible workers completed every case at a cap of three. Increasing the cap to five then reduced day-worker completions from 1,951 to 1,905 without a net gain in either other group. At five, backlog incidence exceeded baseline by 6.0 percentage points with a paired standard error of 4.05 points. Sampling variation leaves the direction of that difference uncertain. Across 54 demand levels, the cap of one lowered observed backlog incidence at 35 and tied at 19. A cap of five lowered incidence at 11, tied at 26 and raised it at 17. Caps six to nine matched five in unfinished cases and shift-specific gain and loss counts at every seed and load, as predicted by the return deadline.

## Release patterns and deadlines

**Table 2. Worlds with at least one overdue case among 200 new seeds. Staggered arrivals face either one deadline or three days per applicant.**

| Cap | One release | Common deadline | Three days each |
|---:|---:|---:|---:|
| 0 | 127 | 180 | 46 |
| 1 | 95 | 165 | 28 |
| 2 | 103 | 159 | 28 |
| 3 | 116 | 158 | 28 |
| 4 | 129 | 158 | 28 |
| 5 | 132 | 158 | 28 |

With new seeds and one release, a cap of one reduced backlog incidence by 16.0 percentage points, paired standard error 2.69 points. With staggered releases and one deadline, increasing the cap from one to three reduced total overdue cases from 327 to 312. Flexible workers added 19 timely completions and day workers lost four. When each cohort received three days, every positive cap lowered total overdue cases from 51 to 32. All 19 gains accrued to flexible workers. The ranking of caps thus depended on how the clock started for staggered arrivals.

## Discussion and conclusion

A small cap allows some otherwise idle time to be used. Additional slots may concentrate access across both sessions among flexible workers, leaving day workers fewer evening openings. This account is consistent with feasible schedules and the group outcomes. Attributing each loss to a specific appointment would require replaying the queue one reservation at a time to separate direct displacement from changes over subsequent days.

The program assigned shifts randomly. Names supplied no information about work constraints. Fixed service times, stable daily availability, guaranteed attendance and equal probabilities for the three schedules may all affect the ranking. The staggered tests also omit continuing arrivals over several weeks. Field use would require local arrival, service-time, attendance and travel data, together with the cost of repeated journeys. The conclusion concerns simulated allocation under common capacity within each schedule. With a single release, permitting one return reduced aggregate backlog while costing some day workers a timely completion. With staggered arrivals, the deadline convention changed the value of additional slots.

## Data and reproducibility

The archive is in `output/experiments/civic_window_rebooking_caps_096f3a42/`. We read `design.json` and `paired_seed_loads.csv`, checking total applications, pending cases and shift-specific gain and loss identities in each row. We replayed all 200 archived seeds and six effective caps at load 30 from day one using enroll and serve_day in `gaworld/public_sector/civic_window.py`. Pending counts, group sizes, completions, gains and losses matched. New scenarios pass only released applicants still within their deadlines to the same functions. The accompanying `summaries.csv` gives all loads and additional tests.

## References

[1] Moynihan D, Herd P, Harvey H. 2015. [Administrative burden: Learning, psychological, and compliance costs in citizen-state interactions](https://doi.org/10.1093/jopart/muu009). Journal of Public Administration Research and Theory 25, 43–69.

[2] Gupta D, Denton B. 2008. [Appointment scheduling in health care: Challenges and opportunities](https://doi.org/10.1080/07408170802165880). IIE Transactions 40, 800–819.

[3] Raz D, Levy H, Avi-Itzhak B. 2004. [A resource-allocation queueing fairness measure](https://doi.org/10.1145/1012888.1005704). ACM SIGMETRICS Performance Evaluation Review 32, 130–141.
