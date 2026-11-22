"""``on_failure="empty"``: an unreachable model reads like an unreadable one.

Every caller in the simulation already has a fallback for an answer it
cannot parse. An answer that never arrives used to raise instead, and the
raise killed the world — which is how a long run lost everything to a
quota or a network blip that happened at minute forty.
"""

from __future__ import annotations

import unittest

from gaworld.llm.providers import LLMRouter


class _StubProvider:
    def __init__(self, name: str, *, fail: bool = False, reply: str | None = None):
        self.name = name
        self.fail = fail
        self.reply = reply
        self.calls = 0

    def call(self, prompt: str) -> str:
        self.calls += 1
        if self.fail:
            raise RuntimeError(f"{self.name} simulated failure")
        if self.reply is not None:
            return self.reply
        return f"hello from {self.name}"


def _make_router(routing, providers):
    router = object.__new__(LLMRouter)
    router.providers = providers
    router.routing = routing
    router.config = {}
    return router


class TestOnFailure(unittest.TestCase):
    def test_the_default_still_raises(self):
        router = _make_router(
            {"default": "a"},
            {"a": _StubProvider("a", fail=True)},
        )
        with self.assertRaises(RuntimeError):
            router.call("hello", allow_fallback=False)

    def test_empty_returns_an_empty_answer_instead_of_raising(self):
        router = _make_router(
            {"default": "a"},
            {"a": _StubProvider("a", fail=True)},
        )
        self.assertEqual(router.call("hello", allow_fallback=False, on_failure="empty"), "")

    def test_an_experiment_policy_outranks_the_degradation(self):
        router = _make_router(
            {"default": "a", "failure_policy": "fail"},
            {"a": _StubProvider("a", fail=True)},
        )
        with self.assertRaises(Exception):
            router.call("hello", allow_fallback=False, on_failure="empty")

    def test_empty_does_not_change_a_successful_call(self):
        router = _make_router(
            {"default": "a"},
            {"a": _StubProvider("a", reply="an answer")},
        )
        self.assertEqual(router.call("hello", allow_fallback=False, on_failure="empty"), "an answer")


if __name__ == "__main__":
    unittest.main()
