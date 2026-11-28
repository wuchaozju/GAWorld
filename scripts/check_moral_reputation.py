"""Real-assembly check: does layer D fire through the actual plugin stack?

The unit tests drive ``MoralPlugin`` with a hand-built context. This script
answers the different question: with the *real* kernel, the *real* builtin
plugin list and the *real* configuration, does a caught opportunistic act
actually reach a neighbour's tie?

Run it directly; it prints what happened.
"""

from __future__ import annotations

import os
import sys
import tempfile
from copy import deepcopy

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gaworld.kernel.context import build_kernel
from gaworld.plugins import builtin_plugins
from gaworld.settings import CONFIG


def main() -> int:
    scratch = tempfile.TemporaryDirectory()
    config = deepcopy(CONFIG)
    config["moral"] = deepcopy(CONFIG["moral"])
    config["moral"]["enabled"] = True
    config["moral"]["profile_path"] = ""
    config["moral"]["output_dir"] = os.path.join(scratch.name, "moral")
    config["records"] = dict(config.get("records", {}))
    config["records"]["output_dir"] = os.path.join(scratch.name, "records")

    ctx = build_kernel(config, load_entry_points=False)
    for plugin in builtin_plugins():
        ctx.registry.register(plugin)
    # The real assembly path: every builtin plugin sets itself up.
    ctx.registry.setup_all(ctx)

    from gaworld.moral.plugin import MoralPlugin

    moral = ctx.registry.get("moral")
    assert isinstance(moral, MoralPlugin), "the moral plugin was not registered"

    actor = {
        "id": 1,
        "name": "行为人",
        "state": {"econ_security": 0.5, "self_control": 0.4, "moral_credit": 0.0},
        "relationships": {"2": {"closeness": 0.9, "trust": 0.6, "friction": 0.3, "obligation": 0.5}},
        "ext": {
            "moral": {
                "v": 1,
                "source": "test",
                "channels": ["rules", "prompt", "voice"],
                "mach": 1.6,
                "narc": 1.4,
                "psych": 1.5,
                "communal": -1.0,
            }
        },
    }
    neighbour = {
        "id": 2,
        "name": "邻居",
        "state": {},
        "relationships": {"1": {"closeness": 0.9, "trust": 0.6, "friction": 0.3, "obligation": 0.5}},
    }
    agents = [actor, neighbour]
    ctx.set_agents(agents)
    ctx.bus.emit("agents.built", sim=ctx, agents=agents)

    before = dict(neighbour["relationships"]["1"])

    # An act the tagger reads as opportunistic, in a social setting where
    # there are people around.
    action = "插队占了别人的位置"
    for _ in range(40):
        ctx.bus.filter(
            "action.selected",
            action,
            agent=actor,
            activity="跟同事开会",
            day=1,
            time_str="10:00",
            location="会议室",
        )
        if "betrayal_history" in neighbour["relationships"]["1"]:
            break

    after = neighbour["relationships"]["1"]
    reached = "betrayal_history" in after
    print(f"目击者信任 {before['trust']} → {after['trust']}")
    print(f"目击者摩擦 {before['friction']} → {after['friction']}")
    print(f"背叛史条目：{len(after.get('betrayal_history', []))}")

    ctx.bus.emit("on_day_end", agents=agents, period_days=1)
    csv_path = os.path.join(config["moral"]["output_dir"], "reputation.csv")
    print(f"审计文件 {csv_path} 存在：{os.path.exists(csv_path)}")
    if os.path.exists(csv_path):
        with open(csv_path, encoding="utf-8") as handle:
            print(handle.read().strip())

    scratch.cleanup()
    return 0 if reached else 1


if __name__ == "__main__":
    raise SystemExit(main())
