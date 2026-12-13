"""Regression coverage for the transcript and sampling notes in group interview exports."""

from gaworld.interview.aggregate import aggregate
from gaworld.interview.report import render_markdown
from gaworld.interview.schema import Answer, Question, Respondent, Transcript


def _report(questions, transcripts):
    return render_markdown(
        title="公交调查",
        context="",
        questions=questions,
        transcripts=transcripts,
        analysis=aggregate(questions, transcripts),
    )


def test_failed_followup_keeps_earlier_answers_and_reasons():
    questions = [
        Question("q1", "会坐公交吗？", kind="boolean"),
        Question("q2", "哪条线最合适？"),
        Question("q3", "还想增设哪些站点？", round=2),
    ]
    respondent = Respondent("agent", "east", "1", "林青")
    transcript = Transcript(
        respondent,
        [
            Answer("q1", boolean=True, text="每天上班都坐。", reason="停车费太高。"),
            Answer("q2", text="二号线。", reason=" 二号线。 "),
        ],
        error="无法连接",
    )
    report = _report(questions, [transcript])
    assert "模拟居民" in report
    assert "群体智能体每题回答一次" not in report
    assert "第 2 轮未能作答" in report
    assert "无法连接" in report
    assert "**回答：是**" in report
    assert "每天上班都坐。" in report and "停车费太高。" in report
    assert report.count("二号线。") == 1
    assert "**Q3. 还想增设哪些站点？**\n\n*（未作答）*" in report


def test_report_explains_weighting_multi_select_and_city_scoped_overlap():
    question = Question("q1", "关心哪些因素？", kind="choice", options=["班次", "票价"], multi=True)
    cohort = Respondent("cohort", "east", "c001", "学生", size=4, members=[1, 2, 3, 4])
    transcripts = [
        Transcript(cohort, [Answer("q1", choice=["班次", "票价"])]),
        Transcript(Respondent("agent", "west", "1", "赵宁"), [Answer("q1", choice=["票价"])]),
    ]
    report = _report([question], transcripts)
    assert "按代表人数加权" in report
    assert "多选" in report and "超过 100%" in report
    assert "重复计入" not in report
    transcripts.append(Transcript(Respondent("agent", "east", "1", "林青"), [Answer("q1", choice=["班次"])]))
    report = _report([question], transcripts)
    assert "1 位居民" in report and "重复计入" in report
    assert "| 代表人数 | 6 人 |" in report
    assert "| 班次 | 2 | 5 | 83.3% |" in report
