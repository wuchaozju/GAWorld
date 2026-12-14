"""Opt-in background population on the shared simulation day boundary."""

from pathlib import Path

from gaworld.kernel import Plugin, SimContext

from .population import Scenario
from .store import World


def configured(config: dict) -> Scenario | None:
    settings = dict(config.get("background_population") or {})
    if not settings.pop("enabled", False):
        return None
    if (config.get("cluster") or {}).get("enabled") or (config.get("distributed") or {}).get(
        "local_agent_ids"
    ):
        raise ValueError("background population requires a single local world clock")
    return Scenario(**settings)


class BackgroundPopulationPlugin(Plugin):
    id = "background_population"

    def setup(self, ctx: SimContext) -> None:
        scenario = configured(ctx.config)
        if scenario is None:
            return
        world = World(Path(ctx.config.get("memory_dir", "output/memory")) / self.id)

        def settle(hook: dict) -> None:
            row = world.advance(hook["day"], scenario)
            ctx.plugin_state(self.id)["latest"] = row

        ctx.bus.on("on_day_end", settle, critical=True)
