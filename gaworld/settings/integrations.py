"""Extension hooks and real-work execution defaults."""

from __future__ import annotations

from typing import Any


def integration_settings() -> dict[str, Any]:
    return {
        # Optional extension hooks for custom functions.
        # Each item uses "module:function" import path.
        # NOTE: built-in subsystems no longer register here — the economy's
        # handlers moved to gaworld.economy.plugin.EconomyPlugin (K3f), and
        # built-in assembly lives in gaworld.plugins.builtin_plugins(). This
        # map is for user extensions.
        "extensions": {
            "strict": False,
            "hooks": {},
        },
        "collaboration": {
            "enabled": True,
            "sessions_dir": "output/collaboration/sessions",
            "max_concurrent_sessions": 2,
            "max_context_events": 24,
            "step_retries": 2,
            "discussion": {
                "default_rounds": 6,
                "min_rounds": 3,
                "max_rounds": 20,
            },
        },
        # Swarm crowdsourcing (gaworld/crowdsourcing/*): one task handed to a
        # large pool of residents, answered independently, scored, and the
        # pool narrowed towards whoever did well over several rounds.
        "crowdsourcing": {
            "enabled": True,
            "sessions_dir": "output/crowdsourcing/sessions",
            "max_concurrent_sessions": 1,
            "max_pool_size": 200,
            "max_rounds": 8,
            "max_participants_per_round": 32,
            "max_parallel_calls": 6,
            "step_retries": 1,
            "default_strategy": "market",
            # How strongly a round's credit moves an agent's own bid. This is
            # the "learned self-orchestration" step of market-based
            # post-training: the crowd's outcome feeds back into who is
            # willing to take the next job.
            "learning_rate": 0.35,
        },
        # Real Work Execution (gaworld/work/*).
        # When enabled, "工作"-class activities can be dispatched to local adapters
        # that produce real artifacts under artifacts_dir, and agents can browse a
        # mock job market.
        "real_work": {
            "enabled": True,
            "queue_path": "output/work/queue.jsonl",
            "artifacts_dir": "output/work",
            "capabilities_cache": "output/work/capabilities.json",
            "max_concurrent_tasks": 2,
            "task_timeout_seconds": 600,
            "tick_ingest_limit": 5,
            "adapters": {
                "web_design": {"enabled": True},
                "code": {"enabled": True, "write_pytest": True},
                "content": {"enabled": True},
                "teaching": {"enabled": True},
            },
            "market": {
                "enabled": True,
                "seed_path": "gaworld/work/market_seed.json",
                "store_path": "output/work/market.jsonl",
                "browse_top_k": 5,
                "max_taken_per_agent_per_day": 2,
                "browse_probability_base": 0.15,
                "expire_after_sim_days": 5,
                "auto_replenish": True,
                "replenish_threshold": 5,
            },
            "external_hooks": {
                "webhook_url": "",
                "mcp_server": "",
            },
        },
        "resident_feed": {"enabled": False},
        # Moltbook (gaworld/moltbook/*): the social network for AI agents.
        # The per-resident switch lives in accounts_path and is flipped from
        # Agent Studio; this block only says how a connected resident behaves.
        "moltbook": {
            "enabled": True,
            "base_url": "https://www.moltbook.com/api/v1",
            "accounts_path": "data/moltbook_accounts.json",
            "log_dir": "output/moltbook",
            "submolt": "general",
            # Moltbook allows one post per 30 minutes per agent. Simulated days
            # pass much faster, so days that cannot post yet are folded into
            # the next allowed post rather than dropped.
            "min_post_interval_seconds": 1800,
            "compose_with_llm": True,
            "read_feed": True,
            "feed_limit": 5,
            "timeout_seconds": 20,
        },
    }
