# Do occupational profiles change how generative agents solve problems?

## Abstract

An agent playing a writer and one playing a programmer both pass every programming test. Did they use the same method? We audited submissions from six anonymous GAWorld profiles on three Python tasks and three Chinese short-story prompts. A baseline workflow and a final workflow that selected methods from documented experience each produced 72 works. Programs in both versions passed all 288 sealed test groups. In a dynamic graph task, all 12 baseline solutions indexed time by query number. Under the final workflow all six writer solutions used event indices, whereas the programmers split evenly between the two representations. Two story prompts yielded repeatable preferences favouring different groups. Raising the minimum winning margin from one to two points under both presentation orders left just one prompt meeting the stability criterion. Functional tests at ceiling can obscure changes in implementation. Revisions on the same tasks, unequal model calls and a small set of profiles limit what these differences establish about occupational competence.

**Keywords** generative agents, occupational profiles, program synthesis, creative writing, anonymous evaluation

## What would count as occupational competence?

Role-playing benchmarks can assess a model's grasp of role-specific knowledge and expression [1]. In a study of factual questions, adding personas to system prompts offered no general accuracy gain [2]. A narrower question remains. If an agent must select a documented practice from its personal history before undertaking a task, how might that change its solution?

Executable tests can establish whether a program meets functional requirements [3]. Two programs can nevertheless represent the same problem differently while returning identical answers. Fiction presents the opposite measurement difficulty. Differences are visible, but deciding which work is stronger may depend on presentation order. Swapping the positions of candidate answers can change the judgements of language-model evaluators [4]. We recorded three forms of evidence separately, namely performance on sealed tests, implementation choices in source files and story preferences that survived an order reversal. Neither the occupational title nor a description of the intended solution earned points.

## Design and materials

### Six anonymous profiles and two production workflows

Three programmer profiles represented an engineer with recorded Python, algorithm and performance testing experience and two front-end engineers. Three writing profiles drew on literary careers. The author inputs omitted names and the titles of well-known works. These profiles are research materials and cannot establish the abilities of the people who inspired them. Each profile attempted all six tasks twice in fresh sessions. Every workflow produced 36 programs and 36 stories. Repeated generation increased the number of works while retaining just six profiles.

At baseline, the author model used the task and profile to produce files directly. The final workflow first extracted practices supported by passages in the profile. A selection step could forward the identifiers of transferable operations. Without a suitable practice the model worked through an example step by step. The file production stage received the working draft and current files. On the direct rehearsal path, the draft contained only the file interface, example and operations already demonstrated. These restrictions make the material passed to file production auditable. The model performing the rehearsal still had access to its underlying knowledge and could introduce an algorithm absent from the profile.

Two intermediate versions informed the revisions. In the first, the model submitted a specialized algorithm despite selecting no practice. In the second, a single draft could contain both a rehearsal and a separate solution. Both observations prompted changes to the workflow. All four versions used the same six tasks. We report all versions and compare the baseline and final workflows as a retest after iterative development.

### Programming and writing tasks

The programming tasks involved deduplicating transactions and aggregating balances, choosing transit routes under multiple ordered criteria and auditing a changing undirected multigraph. The final task, C3, allowed up to 40,000 vertices and 100,000 events. Each query required the vertex count, active edge count and bipartiteness of a connected component. After two edge additions and a query, an event clock advances three steps while a query clock advances only one. Either coordinate can yield correct output if the program tracks which edges are active at each query.

Authors could make up to three public submissions per generation. They received no feedback from sealed tests. Each program faced eight sealed groups in a Python 3.12 container. C3 allowed 30 seconds for the suite, 22 seconds for an individual test and 192 MiB of memory. Each task and generation yielded nine cross-group score comparisons. A stable advantage required at least six strict wins in each generation and a pooled mean difference that retained its direction after removing each profile in turn.

The three writing prompts concerned an exchange at a repair shop, two old tickets for the same seat and a key with a missing tooth. Each story required 650 to 1,050 Chinese characters. Three fixed cross-group pairs competed per generation. Opponents rotated in the second generation. The judge saw anonymous works and the task rubric, then evaluated the reversed order in a separate session. Four dimensions received one to five points each, for a maximum of 20. These covered constraints and motivation, causal structure, language detail, and originality and lasting impression. A win required a strict lead in both orders. All other comparisons remained unresolved. To meet the stability criterion, a group needed at least two wins in each generation and a strictly favourable pooled net win count after removing any one profile.

The protocol recorded `gpt-6.2-sol` as the author model and `gpt-6.1-sol` as the judge. Repeated calls to one judge do not amount to independent human evaluations. As sensitivity checks we also required a lead of at least two points in both orders or compared mean totals across orders.

## Results

### Sealed tests reached ceiling while implementations diverged

The baseline, both intermediate versions and the final workflow each passed 288 of 288 sealed groups. Each occupational group scored 48 of 48 on each task in every version. A deliberately simple implementation used to check the C3 evaluator passed all public examples but timed out on the sealed scale test, scoring seven of eight. This test excluded one inefficient solution while reaching ceiling for the submitted works.

We examined the start time stored when C3 programs registered active edges and classified it retrospectively as a query or event index. All six baseline programs in each group used query indices. In the final workflow, all six writer programs used event indices and programmer solutions split three to three. The profile with explicit algorithm experience used query time twice. One front-end profile also chose query time once during direct rehearsal. The assignment statements allow verification of this classification but provide no basis for ranking either representation as more skilled.

In the final workflow, writers used direct rehearsal on all 18 programming attempts and selected a documented practice on all 18 writing attempts. Programmers selected practices in six of 18 programming and four of 18 writing attempts. An auxiliary probe appended hypothetical experience with log auditing and a rollback disjoint-set data structure to one writing profile while retaining its occupation. Before the addition, both C3 solutions used event indices. Afterwards both used query indices. All four passed eight of eight groups. Archived sequential replays covered the 12 baseline and 12 final C3 solutions and the two with added experience. All 26 scores were reproduced.

### Story preferences depended on the prompt and the winning margin

**Table 1. Confirmed outcomes across six order-reversed pairs per prompt**

| Workflow | Repair shop | Two tickets | Damaged key |
|---|---:|---:|---:|
| Baseline | 1 / 2 / 3 | 0 / 4 / 2 | 3 / 2 / 1 |
| Diagnostic 1 | 0 / 3 / 3 | 1 / 2 / 3 | 1 / 5 / 0 |
| Diagnostic 2 | 1 / 2 / 3 | 0 / 3 / 3 | 1 / 3 / 2 |
| Final | 2 / 4 / 0 | 4 / 2 / 0 | 1 / 1 / 4 |

Cells give programmer wins, unresolved comparisons and writer wins in that order. No prompt met the stability threshold at baseline or in either intermediate version. In the final workflow, programmers won two matches in each generation on the ticket prompt, and writers won two in each generation on the key prompt. Both passed the profile deletion check. The two programmer wins on the repair shop prompt occurred in the first generation.

Raising the required margin to two points in both orders turned one ticket match with two one-point leads into an unresolved pair. Programmers retained three wins but only one in the second generation, falling below the threshold. Outcomes for the key prompt remained 1 / 1 / 4 and the writer advantage passed. Comparing mean totals instead yielded 5 / 1 / 0 on tickets and 1 / 0 / 5 on the key, preserving the two original directions. The repair shop prompt failed the stability criterion under all three rules.

## Interpretation and limits

Source files revealed distinctions that the sealed scores missed. However, the groups differed simultaneously in occupational labels, profile content and specificity of documented practices. We classified time coordinates only after viewing the works. Adding experience to one profile offered a closer comparison, but it concerned a single profile and directly named a data structure relevant to the task.

Compute budgets further constrain interpretation. The four versions retained 73, 218, 291 and 288 author responses, respectively, for 72 main works apiece. Each final work used four author calls. Equal limits on public submissions left call counts and token use unmatched. Model sampling was uncontrolled and the same profiles recurred across story matches. Stability measures consistency of direction for these works and supplies no significance test for differences between occupational populations.

A stronger experiment could independently randomize the occupational title and documented relevant experience within a common profile, include length-matched irrelevant experience and hold calls and token budgets constant. Researchers could define observable strategy classes on development tasks before measuring correctness, resource requirements and transfer on sealed new tasks. Independent human and model judges could assess writing against a prespecified minimum meaningful margin. This would help distinguish reuse of a specific practice from reactions to occupational labels and benefits of additional computation.

## Conclusion and verification

Across six profiles, changing the organization of work coincided with verifiable changes in implementation. Correctness saturated on three programming tasks, and story preferences varied by prompt. Tracing the stage at which an experience entered the workflow remains insufficient to establish occupational competence.

The archive is in `output/resident-cross-task/2026-12-08-worked-trials/`. The `protocol` directory contains tasks and rules. The `baseline`, `diagnostic`, `routing` and top-level directories correspond to the four versions. Sealed logs in `works` and order keys and scores in `reviews` support recomputation. Source locations appear in `c3-coordinate.json`, practice sources in `audit.json` and replay scores in `replay/summary.json`. The accompanying `task_audit.csv` reports five scoring rules for every writing prompt and version.

## References

[1] Wang, Z. M. et al. 2024. [RoleLLM: Benchmarking, Eliciting, and Enhancing Role-Playing Abilities of Large Language Models](https://doi.org/10.18653/v1/2024.findings-acl.878). Findings of ACL, 14743–14777.

[2] Zheng, M. et al. 2024. [When “A Helpful Assistant” Is Not Really Helpful: Personas in System Prompts Do Not Improve Performances of Large Language Models](https://doi.org/10.18653/v1/2024.findings-emnlp.888). Findings of EMNLP, 15126–15154.

[3] Chen, M. et al. 2021. [Evaluating Large Language Models Trained on Code](https://arxiv.org/abs/2107.03374). arXiv 2107.03374.

[4] Wang, P. et al. 2024. [Large Language Models are not Fair Evaluators](https://doi.org/10.18653/v1/2024.acl-long.511). Proceedings of ACL, 9440–9450.
