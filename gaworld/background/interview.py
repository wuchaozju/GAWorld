"""Give a background resident an exclusive foreground turn through GAWorld's interview runner."""

from __future__ import annotations

import json

from gaworld.interview.runner import AskFn, run_round
from gaworld.interview.schema import Question, Respondent, SessionSpec

from .population import MODES, Scenario
from .store import World

KEEP_MODE = "保持原方式"
NEXT_MODE = Question("next_mode", "从明天起，你决定采用哪种通勤方式？", "choice", [KEEP_MODE, "骑车", "公交"])


class StaleInterview(ValueError):
    """The clock moved after the resident was shown in the console."""


def interview(
    world: World,
    number: int,
    *,
    ask: AskFn,
    source: str,
    question: str | None = None,
    expected_day: int | None = None,
    request_id: str | None = None,
    affected_only: bool = False,
) -> dict:
    # Day-boundary interviews freeze this world clock. If the worker dies or the model
    # fails, both the previous commute preference and the interview history stay intact.
    with world.edit() as pop:
        foreground = pop.resident(number, tier="foreground")
        uid = foreground["id"]
        previous = [entry for entry in pop.interviews if entry["foreground"]["id"] == uid]
        if request_id:
            for entry in previous:
                if entry.get("request_id") == request_id:
                    return entry
        if expected_day is not None and expected_day != pop.day:
            raise StaleInterview("场景日期已变化，请刷新后重新采访。")
        if affected_only and not foreground["affected_days"]:
            raise ValueError("这位居民没有停运经历。")
        persona = (
            f"你是合成居民 {uid}，现在在前台接受采访。根据实际记录回答，未知的经历请说不知道。\n"
            + json.dumps(foreground, ensure_ascii=False)
        )
        if previous:
            persona += "\n上次采访：" + json.dumps(previous[-1]["transcript"]["answers"], ensure_ascii=False)
        respondent = Respondent("agent", "background", uid, f"居民 {uid}")
        question = question or "最近一次公交停运是哪一天？你当天如何到岗，或是否缺勤？"
        questions = [Question("experience", question), NEXT_MODE]
        (transcript,) = run_round(
            SessionSpec(questions, [respondent]), persona_fn=lambda _: persona, ask_fn=ask
        )
        if (
            transcript.error
            or len(transcript.answers) != 2
            or any(a.error or a.unparsed for a in transcript.answers)
        ):
            raise ValueError(f"interview incomplete: {transcript.to_dict()}")
        (choice,) = transcript.answers[-1].choice
        if choice != KEEP_MODE:
            pop.columns["mode"][pop.index(number)] = MODES.index(choice)
        record = {
            "source": source,
            "foreground": foreground,
            "questions": [q.to_dict() for q in questions],
            "transcript": transcript.to_dict(),
            "returned": pop.resident(number),
        }
        if request_id:
            record["request_id"] = request_id
        pop.interviews.append(record)
        pop.followups.setdefault(str(number), [])
    return record


def paired_answers(
    people: dict, journeys: list[dict], scenario: Scenario, question: str, ask: AskFn
) -> dict[str, str]:
    """Ask one identical open question using only the observed commute history of each arm."""
    personas = {}
    for arm, person in people.items():
        service = (
            "公交正常开行。"
            if arm == "normal"
            else (f"{scenario.closure_line}号线在第{scenario.closure_start}至{scenario.closure_end}天停运。")
        )
        diary = []
        for row in journeys:
            trip = row[arm]
            outcome = {
                "off": "未排班",
                "missed": "停运缺勤",
                "diverted": "公交换乘后迟到到岗",
                "attended": f"{trip['commute']}到岗",
            }[trip["status"]]
            diary.append(f"{row['day']} {outcome}")
        personas[arm] = (
            f"你是合成居民 {person['id']}。请用第一人称，只依据自己的记录作答。记录以外的细节请说不清楚。"
            + json.dumps(person, ensure_ascii=False)
            + "\n"
            + service
            + "\n逐日通勤（模拟日、结果）：\n"
            + "\n".join(diary)
        )
    return ask_scenarios(people["normal"]["id"], personas, question, ask)


def ask_scenarios(uid: str, personas: dict[str, str], question: str, ask: AskFn) -> dict[str, str]:
    respondents = [Respondent("agent", arm, uid, uid) for arm in personas]
    transcripts = run_round(
        SessionSpec([Question("experience", question)], respondents),
        persona_fn=lambda respondent: personas[respondent.city],
        ask_fn=ask,
    )
    answers = {}
    for transcript in transcripts:
        if transcript.error or len(transcript.answers) != 1:
            raise ValueError("interview incomplete: missing transcript")
        answer = transcript.answers[0]
        if answer.error or answer.unparsed or not answer.text.strip():
            raise ValueError("interview incomplete: missing answer")
        answers[transcript.respondent.city] = answer.text
    return answers
