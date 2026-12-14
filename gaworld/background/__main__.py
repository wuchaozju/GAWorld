"""Operate a background world locally, including live interviews through a local Ollama server."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from gaworld.interview.schema import Question, Respondent

from .experiment import run_scenario
from .interview import interview
from .population import Scenario
from .store import World


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    scenario = commands.add_parser("scenario", help="run the measured 30-day closure and interview")
    scenario.add_argument("directory", type=Path, help="new experiment directory")
    init = commands.add_parser("init", help="create an offline background world at day zero")
    init.add_argument("world", type=Path)
    init.add_argument("--closure-line", type=int, default=1, help="1–8, or 0 for normal service")
    init.add_argument("--closure-start", type=int, default=8)
    init.add_argument("--closure-end", type=int, default=12)
    for command in (scenario, init):
        command.add_argument("--size", type=int, default=50_000)
        command.add_argument("--seed", type=int, default=42)
    talk = commands.add_parser("interview", help="interview one resident of a saved world")
    talk.add_argument("--question", help="override the opening question")
    for command in (scenario, talk):
        command.add_argument("--model", required=True, help="installed Ollama model name")
        command.add_argument("--port", type=int, default=11434, help="local Ollama port")
    show = commands.add_parser("resident", help="show a saved resident and their interview history")
    advance = commands.add_parser("advance", help="continue a saved world up to this absolute day")
    advance.add_argument("--day", type=int, required=True)
    for command in (show, talk, advance):
        command.add_argument("world", type=Path, help="directory containing population.npz")
    for command in (show, talk):
        command.add_argument("--id", type=int, required=True, help="numeric part of bg:ID")

    args = parser.parse_args(argv)
    if args.action in ("scenario", "interview"):
        from gaworld.llm.providers import OllamaProvider

        provider = OllamaProvider(
            f"http://127.0.0.1:{args.port}/api/generate", args.model, think=False, num_ctx=4096, attempts=1
        )

        def ask(respondent: Respondent, question: Question, prompt: str, images: list[dict[str, str]]) -> str:
            return provider.call(prompt, seed=42, temperature=0, max_tokens=384)

        source = f"ollama:{args.model}"

    if args.action == "scenario":
        report = run_scenario(args.directory, Scenario(args.size, args.seed), ask=ask, source=source)
        result = {
            key: report[key]
            for key in (
                "closure_totals",
                "settlement_seconds",
                "interview_seconds",
                "elapsed_seconds",
                "simulation_peak_rss_bytes",
            )
        }
    elif args.action == "init":
        world = World(args.world)
        config = Scenario(args.size, args.seed, args.closure_line, args.closure_start, args.closure_end)
        world.advance(0, config)
        result = {"world": str(world.directory), "size": config.size}
    elif args.action == "interview":
        result = interview(World(args.world), args.id, question=args.question, ask=ask, source=source)
    elif args.action == "advance":
        result = World(args.world).advance(args.day)
    else:
        world = World(args.world)
        result = {"resident": world.resident(args.id), "interviews": world.history(args.id)}
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
