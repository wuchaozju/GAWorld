# Running schools and universities
> **类型**：使用教程 ｜ **状态**：✅ 可用 ｜ **更新**：2026-12-13 ｜ [文档索引](../README.en.md)
> [中文](SCHOOL_SYSTEM.md) | English

Open **Organizations → University** and enable schools and universities for the next run. The switch covers all school stages and is off by default. The sample city offers preschool, primary and secondary schools, vocational education, associate and undergraduate programs, and master's and doctoral supervision. All capacities and program lengths are scenario inputs.

Open **City → Schools and university programs in the active world** for places, applicants, waiting lists and resource constraints. Select a resident in **Agent Studio → Enrollment and progress** for current courses, outstanding requirements, placement, supervision and certificates. The school calendar runs March 1–June 30 and September 1–January 31 by default. The simulation must cross an intake date to admit applicants.

## Use the university registrar

- Open `/console#organizations?tab=university` to search by institution, department or program. Before the first run you see the configured curriculum. Once a run has recorded a catalog, its figures include students on leave. Outstanding offers reserve seats, and supervision capacity can limit admissions.
- Select a student in the roster or look up a resident by ID. During a live run, owners and administrators can submit applications, confirm enrollment, decline an offer, change programs, manage leave, sign off placements and approve reviews. Available actions depend on the student's record. An application enters the next intake.
- Check the request status and any error before relying on a change. An unprocessed request does not carry over to the next run. Other viewers can inspect the records.
- Use `GET /api/education/schools?view=university` for the catalog. Append `&program=nursing` for a program roster.

## Reproduce a placement constraint

Use the JSON in the [three-day example](SCHOOL_SYSTEM.md) in a fresh world that runs residents 1 and 2. It starts September 1, 2025 and gives both residents the same nursing program as their first choice. Run three days. Provided both finish theory and attend their scheduled activities, one can graduate with a single hospital placement. Start a second world from identical inputs, change only the placement capacity to two, and compare their graduation records. The parallel-worlds report includes cohort counts in `education_cohorts` and exports `education_cohorts.csv`. Graduation count differences require matching observation dates and rosters.

## Configure the study

- Set `education.terms` to pairs of opening and closing dates expressed as month and day. Program entries define school, department, stage, capacity and number of terms. Programs can specify entry credentials, service districts, a mentor pool, review milestones and a placement provider. Students keep the curriculum assigned at enrollment.
- Set ordered initial preferences under `education.students.<id>.choices` and subsequent preferences under `next_choices`. Explicit eligibility and priority precede seeded ties. Enable `manual_report` to hold an offer until the resident accepts or declines. Declining releases a place to the original waiting list. A generic university-student label can remain unassigned.
- Courses support prerequisites, elective status, credits, teachers, rooms and time slots. Assign a resident teacher with `teacher_id`. Student options include `electives`, `max_courses`, `busy_slots`, `club` and `support`. The daily simulation places commitments on the resident schedule and records conflicts with caregiving or part-time work. Coarse steps estimate attendance over the period. Set `practice.requires_signoff` for explicit placement approval. Graduate milestones require an individual review by default.
- Set `tuition_cents`, `aid_cents` and the overlapping share of the household estimate, `overlap_cents`, in integer cents. Aid requires a funded source and a finite `aid_budget_cents`; public funding also requires an active public sector. The transaction receipt distinguishes money received from outstanding fees. With the economy disabled, invoices stay pending.

## Inspect or change a resident

Send `{"resident_id":2,"action":"transfer","target":"accounting"}` to `POST /api/interventions/education.change` to request a same-stage transfer. Other actions are `apply`, `report`, `decline`, `pause`, `resume`, `withdraw`, `absence`, `mentor`, `review`, `signoff` and `outcome`. For a review, supply the next milestone as the target. Check the intervention queue for the result.

Read the resident's evidence and invoices at `GET /api/education/resident?id=2`. Use `GET /api/education/schools?cohort=1` for intake-day counts. On-time graduation uses actual enrolled residents as its denominator. The six-month employment denominator includes only graduates who reached the observation date, with unknown outcomes reported separately. Restarting a stateful run continues its world-local records. Resetting the simulation clears them.
