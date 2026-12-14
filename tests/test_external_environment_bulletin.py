import json

from gaworld.env.system import EnvironmentSystem, RemoteEnvironmentClient
from gaworld.sim._utils import _format_external_env_event


def test_generator_gets_city_context_and_can_report_a_quiet_day():
    prompts = []

    def llm(prompt, **kwargs):
        prompts.append(prompt)
        return json.dumps({"day_summary": "今日外部环境总体平稳。", "day_events": []})

    env = EnvironmentSystem(
        {
            "background": "柳溪镇以陶器生产为主。",
            "external_environment": {"enabled": True, "generator": {"description": "雨季即将结束。"}},
        },
        llm_fn=llm,
    )
    assert env.start_day(1, day_context={"sim_date": "2048-06-02"}) == []
    prompt = prompts[0]
    assert "柳溪镇以陶器生产为主。" in prompt
    assert "雨季即将结束。" in prompt
    assert "2048-06-02" in prompt
    assert "0–4 条" in prompt
    assert "可观察" in prompt
    assert "留给居民模拟" in prompt


def test_run_log_and_both_tick_contexts_label_event_strength():
    event = {"type": "economic", "topic": "market", "severity": 0.32, "description": "批发市场调整报价。"}
    expected = "经济·市场（事件强度 0.32/1） 批发市场调整报价。"
    assert _format_external_env_event(event) == expected
    env = EnvironmentSystem({})
    remote = RemoteEnvironmentClient({})
    for client in (env, remote):
        client._current_events = [event]
        assert expected in client.get_context_text()
    assert _format_external_env_event({**event, "type": "technology", "topic": "adoption"}).startswith(
        "科技·技术采用（事件强度 0.32/1）"
    )


def test_custom_topics_and_legacy_event_text_remain_readable():
    event = {"type": "river", "topic": "tides", "name": "潮位上升"}
    assert _format_external_env_event(event) == "river·tides 潮位上升"
    assert _format_external_env_event("潮位上升") == "潮位上升"


def test_rule_fallback_reports_only_the_generated_market_and_technology_changes():
    env = EnvironmentSystem(
        {
            "external_environment": {
                "enabled": True,
                "seed": 42,
                "natural": {"enabled": False},
                "political": {"enabled": False},
                "economic": {
                    "market_news_threshold_pct": 0,
                    "macro_event_chance": 1,
                    "macro_events": ["建材批发价回落"],
                },
                "technology": {"daily_tech_chance": 1, "tech_events": ["图书馆启用自助还书机"]},
            }
        },
        llm_fn=lambda *args, **kwargs: "{}",
    )
    events = {event["topic"]: event for event in env.start_day(1)}
    change = env.export_runtime_state()["market_index"] - 100
    direction = "上涨" if change > 0 else "下跌"
    assert events["market"]["description"] == f"模拟市场指数今日{direction}{abs(change):.2f}%。"
    assert events["macro"]["description"] == "建材批发价回落"
    assert events["adoption"]["description"] == "图书馆启用自助还书机"
