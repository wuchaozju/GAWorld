"""Explicit HBE assembly: never load legacy mutating hooks alongside it."""

from gaworld.kernel import Plugin, SimContext

from .contracts import HBEError
from .execution import WorldExecutor


class HumanBehaviorPlugin(Plugin):
    id = "human_behavior"

    def setup(self, ctx: SimContext) -> None:
        if not ctx.config.get("human_behavior", {}).get("enabled", False):
            return
        if ctx.config.get("extensions") or ctx.config.get("plugins"):
            raise HBEError("UNSUPPORTED_FEATURE", "unadapted hooks/plugins")
        ctx.extras["human_behavior_executor"] = WorldExecutor(ctx, ctx.extras["human_behavior_store"])
