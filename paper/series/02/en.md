# How far does silence spread after an agent is interrupted?

## Abstract

After four interruptions at departmental meetings, will an agent volunteer to speak at a project review, a community discussion or lunch? We tested GAWorld's cue-based learning rule using 43 simulated residents and 16 choice seeds per resident. We compared frozen copies that had been interrupted, heard and acknowledged, or left untrained. Relative to acknowledgement, interruption reduced speaking rates by 23.5 percentage points at meetings, 17.4 at reviews and 7.7 in community discussions. Rates were identical at lunch. After four corrective responses, meeting participation exceeded that of agents who simply waited by 20.6 percentage points. Reassigning seed pairs within residents left the speaking-rate contrast unchanged but produced many apparent switches from public speech to private conversation where the original pairing yielded none. Thus a specified rule produced a gradient across settings, whereas inferences about how one action replaced another depended on how the random draws were paired. The results concern an offline choice model with researcher-defined similarities between settings.

**Keywords** implicit learning, transfer across contexts, speaking behaviour, paired simulation, common random numbers

## Why distinguish speaking rates from action transitions?

Organizational research examines when people voice or withhold opinions and how individual and organizational conditions influence that decision [1]. A simulated resident who stays quiet during a meeting might be listening until someone else speaks or planning to approach a colleague privately. Both decisions count equally towards the public speaking rate. Distinguishing them requires a record of individual actions.

Research on learning relates generalization to similarity between stimuli [2]. Work on memory interference also emphasizes how retrieval context shapes the expression of prior experience [3]. These ideas suggest two questions about a computational implementation. First, will an association survive the intervening steps of scoring, random selection and action filtering strongly enough to change the rate of speaking? Second, when two copies of a resident take different actions, can the comparison reveal which action would replace speech?

We addressed these questions separately. We first tested transfer and corrective feedback under the original protocol. We then changed the pairing of decisions across the same two branches using the existing records. This second analysis preserves each resident's entire distribution of actions while testing whether common random numbers shape the apparent transitions between choices.

## Model and methods

### A learning rule with calculable predictions

Each setting has three cues describing location, audience and turn-taking. A departmental meeting takes place at work, addresses the whole gathering and has a moderator. A project review allows free turns and shares two meeting cues. A community discussion retains only the public audience. A lunch conversation shares none. Unseen cues start at zero. Interruption assigns a target of −1. Listening to the speaker and responding assigns +1. For each current cue with value a and feedback target r, the updated value is 0.75a + 0.25r. Waiting and private conversation leave these associations unchanged.

The action selector adds 0.55 times the mean of the three current cue values to the speech score. It subtracts half this adjustment from each alternative. Feedback therefore affects one component of a choice that also involves individual traits and stochastic selection. After four identical responses the trained cues have an absolute value of 0.6836. The absolute adjustments to the speech score are consequently about 0.376, 0.251, 0.125 and 0 in the four settings. This ordering follows directly from the rule. The resulting choice proportions also depend on the weights of the alternatives and the sampling process.

### Training, transfer and recovery

Matching identifiers and names across the initial state and personality tables of a synthetic Hangzhou population yielded 43 profiles. We copied emotion, stress, financial security and personality attributes across branches. Explicit memory started empty. The experiment invoked the action selection stage of the stepwise simulation offline without a language model. Each setting offered the same three options, namely speaking, listening first or talking privately later.

Residents received one assigned speaking turn at a departmental meeting on each of four days. One branch always experienced interruption. Another was always heard and acknowledged. The system recorded feedback only after the speaking action was executed. An untrained copy provided a neutral reference. From each frozen history we removed action assignments and recorded the first free choice in each of the four settings. Each probe used a fresh copy that was discarded afterwards, keeping its feedback out of later tests. A further project review retained the learned values but disabled their contribution to choice scores.

The recovery experiment started from the common state after four interruptions. Three branches received assigned turns with acknowledgement, assigned turns with continued interruption, or attendance with instructions to wait. We saved snapshots after 0, 1, 2 and 4 additional meetings and tested them at departmental meetings and project reviews. Every transfer and recovery probe ran at the same time on simulated day nine. This design compares amounts of training and cannot estimate forgetting with elapsed time.

### Estimation and sensitivity to pairing

Each condition used 16 choice seeds numbered 0 to 15. The seed, resident identifier and probe day jointly determined a random stream. Common random numbers provide a way to compare stochastic systems [4]. Here each condition yielded 688 choices. We averaged the differences in speaking indicators across seeds within a resident, then resampled the 43 residents with replacement 2,000 times to obtain 95% percentile intervals. The intervals describe uncertainty within the resident sampling frame and fixed model. They carry no multiplicity adjustment.

In an additional analysis we paired seed j in the acknowledged branch with seed j plus k in the interrupted branch of the same resident, wrapping back to zero after 15. The offset k ranged from 0 to 15. Zero restored the original pairing. Each seed appeared once per offset. This procedure changes the joint distribution of potential actions while retaining each resident's speaking counts under both histories.

## Results

### Three settings showed differences in the same direction

**Table 1. Speaking counts in 688 free choices per condition**

| Setting | Interrupted | Heard | Gap in points | 95% interval |
|---|---:|---:|---:|---:|
| Meeting | 149 | 311 | −23.5 | [−26.6, −20.5] |
| Review | 170 | 290 | −17.4 | [−20.6, −14.2] |
| Community | 207 | 260 | −7.7 | [−9.6, −6.0] |
| Lunch | 234 | 234 | 0 | [0, 0] |

Untrained residents spoke 234 times in every setting. Against that common reference, the interrupted group spoke 85 fewer times at the meeting, a fall of 12.4 percentage points. Acknowledged residents spoke 77 more times, a gain of 11.2 points. Comparing the extreme histories combines the decline after adverse feedback with the rise after favourable responses. Compared with the untrained group, interrupted agents spoke 9.3 percentage points less often at reviews and 3.9 points less often in community discussions.

Over 16 probes per profile, 42 residents spoke less often after interruption than after acknowledgement at departmental meetings, and one tied. At reviews and community discussions, 40 and 32 residents spoke less often, respectively. At lunch the two histories yielded identical scores and actions in every matched pair. Disabling the learned adjustment at reviews produced the same pairwise agreement. Both checks accord with the assigned cues and shared random streams.

### The association crossed zero after two corrective responses

**Table 2. Additional meetings after interruption and subsequent speaking counts**

| Further meetings | Cue after support | Heard | Waited | Interrupted |
|---|---:|---:|---:|---:|
| 0 | −0.684 | 149 | 149 | 149 |
| 1 | −0.263 | 199 | 149 | 140 |
| 2 | +0.053 | 236 | 149 | 133 |
| 4 | +0.467 | 291 | 149 | 117 |

Two acknowledgements brought the meeting count to 236, close to the 234 untrained choices. After four, meeting participation exceeded waiting by 20.6 percentage points (95% interval [17.4, 23.7]) and continued interruption by 25.3 points ([22.1, 28.6]). At the project review, four acknowledgements yielded 268 speaking choices compared with 170 after waiting, a difference of 14.2 percentage points ([11.6, 16.9]). Disabling the learned score adjustment yielded 234 speaking choices for all three recovery branches at the meeting. Their scores and actions matched within every pair.

### The inferred replacement action depended on the pairing

In the original meeting pairs, 243 actions differed across histories. Reading each pair from acknowledgement to interruption, 162 switched from speaking to listening and 81 from listening to private conversation. None switched directly from speech to private conversation. Taken alone, these paths might suggest that everyone who gave up public speech chose to wait.

Shifting by one seed produced 106 switches from speech to listening, 133 from speech to private conversation and 77 in the opposite direction from either silent option to speech. The net loss remained 162 speaking choices. Across the 15 nonzero offsets, direct switches from public speech to private conversation ranged from 115 to 139. The original and offset pairings preserve exactly the same action totals within each branch. The marginal rates alone cannot recover which alternative replaces a given speaking action.

## Discussion and conclusion

The experiment connects an explicit learning assumption to an observable choice. More shared cues give a trained history more influence on the speech score. Turning off that influence restored exact agreement in scores and choices. The waiting branch also has a clear explanation. Without an executed speaking action, the rule neither updates nor automatically decays the association. The speed of recovery therefore depends on the imposed learning rate and the supply of corrective speaking opportunities.

Two interpretations of behaviour deserve separate treatment. Researchers can report how many more speaking choices followed acknowledgement under a fixed model and set of draws. A claim that a particular resident would have replaced speech with private conversation additionally requires a justification for coupling the two histories to particular random draws. The offset analysis preserves each person's behaviour totals while changing the account of what replaced speech.

Future tests could reserve unfamiliar settings before training, have independent raters judge their similarity and compare equal cue weights with learned representations and explicit recall alone. Allowing residents to choose during training would test whether infrequent speakers can obtain enough corrective feedback on their own. The present experiment establishes that this specified mechanism can transfer and revise a preference for speaking within the program. It measures neither psychological safety among employees nor how many speaking opportunities would restore participation at real meetings.

## Data and verification

We used `protocol.json`, `decisions.jsonl`, `recovery_states.json` and `summary.json` under `output/implicit-learning/social-v2-20261204-verified/`. The accompanying `choices.csv` gives action counts and resident-level directions for each comparison. Match records on `cell`, `agent_id` and `seed`, then shift seeds cyclically within residents to reconstruct the sensitivity analysis. The update and probe implementations are in `gaworld/cognition/implicit_learning.py` and `gaworld/sim/social_experiment.py`. To repeat the experiment, check the protocol's input hashes, then run the `social-v2` protocol of `gaworld.sim.meeting_experiment` with 16 seeds and a fresh output directory.

## References

[1] Morrison, E. W. 2014. [Employee Voice and Silence](https://doi.org/10.1146/annurev-orgpsych-031413-091328). Annual Review of Organizational Psychology and Organizational Behavior 1, 173–197.

[2] Shepard, R. N. 1987. [Toward a universal law of generalization for psychological science](https://doi.org/10.1126/science.3629243). Science 237, 1317–1323.

[3] Bouton, M. E. 1993. [Context, time, and memory retrieval in the interference paradigms of Pavlovian learning](https://doi.org/10.1037/0033-2909.114.1.80). Psychological Bulletin 114, 80–99.

[4] Glasserman, P. & Yao, D. D. 1992. [Some Guidelines and Guarantees for Common Random Numbers](https://doi.org/10.1287/mnsc.38.6.884). Management Science 38, 884–908.
