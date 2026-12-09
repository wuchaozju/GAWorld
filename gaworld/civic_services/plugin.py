"""CivicServicesPlugin — schools, clinics and counters as places with a service.

Inert unless ``public_sector.modules.services`` is on. While on:

- the city's POIs get a service profile at the start of the run: quality,
  capacity, catchment, and whether the government runs it.
- the day's service budgets are spread over the services they cover, so a
  government's spending shows up as quality rather than as a number nobody
  sees.
- a resident who arrives at a service **uses** it: how well it goes
  depends on the quality and on how far they had to travel. A service that
  falls short leaves a grievance, which the opinion module picks up.
- the day's service numbers land in ``public_sector.service``.
"""

from __future__ import annotations

from typing import Any

from gaworld.kernel import Plugin


class CivicServicesPlugin(Plugin):
    id = "civic_services"

    def setup(self, ctx):
        from gaworld.civic_services import model

        self._model = model
        section = ctx.config.get("public_sector") or {}
        modules = section.get("modules") if isinstance(section, dict) else None
        self._enabled = bool((modules or {}).get("services"))
        if not self._enabled:
            return
        self._budgets = dict(section.get("civic_services") or {})
        ctx.bus.on("on_simulation_start", self._start, priority=40)
        ctx.bus.on("on_day_start", self._allocate, priority=40)
        ctx.bus.on("agent.moved", self._arrive, priority=9)
        ctx.bus.on("on_day_end", self._record, priority=-47)

    # -- the profiles ---------------------------------------------------------

    def _start(self, hook_ctx):
        """Give every service in the city its profile."""
        ctx = hook_ctx["sim"]
        city_map = hook_ctx.get("city_map") or {}
        state = ctx.plugin_state(self.id)
        profiles: dict[str, dict[str, Any]] = {}
        for node in (city_map.get("nodes") or {}).values():
            profile = self._model.profile_for(node, owner="government")
            if profile:
                profiles[profile["id"]] = profile
        state["profiles"] = profiles
        state["served"] = {}
        state["city_map"] = city_map

    # -- the daily budget -----------------------------------------------------

    def _allocate(self, hook_ctx):
        """Spread the day's service budgets over the services they cover."""
        ctx = hook_ctx["sim"]
        state = ctx.plugin_state(self.id)
        profiles = state.get("profiles") or {}
        if not profiles:
            return
        population = self._population(ctx)
        self._model.allocate(profiles, self._budgets, population)
        state["population"] = population

    def _population(self, ctx) -> dict[str, int]:
        """How many residents live in each district."""
        counts: dict[str, int] = {}
        for agent in ctx.agents or []:
            if not isinstance(agent, dict):
                continue
            district = str(agent.get("district") or "")
            if district:
                counts[district] = counts.get(district, 0) + 1
        return counts

    # -- arriving -------------------------------------------------------------

    def _arrive(self, hook_ctx):
        """Settle the service a resident just walked into."""
        ctx = hook_ctx["sim"]
        agent = hook_ctx.get("agent")
        if not isinstance(agent, dict):
            return
        movement = hook_ctx.get("movement") or {}
        if not movement.get("just_arrived"):
            return
        state = ctx.plugin_state(self.id)
        profiles = state.get("profiles") or {}
        location = str(movement.get("resolved_location") or "")
        profile = profiles.get(location)
        if profile is None:
            for candidate in profiles.values():
                if str(candidate.get("name") or "") == location:
                    profile = candidate
                    break
        if profile is None:
            return
        travel = movement.get("travel") or {}
        outcome = self._model.deliver(profile, agent, travel.get("minutes", 0))
        ext = ctx.agent_ext(agent, self.id)
        ext["services"] = int(ext.get("services") or 0) + 1
        ext["last_effect"] = outcome["effect"]
        ext["last_service"] = profile["id"]
        # The health module reads its own store, so the factor is written
        # there rather than making health depend on this package.
        if profile.get("kind") in ("hospital", "clinic"):
            ctx.agent_ext(agent, "health")["service_factor"] = self._model.recovery_factor(outcome["effect"])
        if outcome.get("grievance"):
            ext["grievance"] = str(outcome["grievance"])[:200]
            # The public sector reads the grievance from its own namespace, so
            # the two agree on what the resident is unhappy about.
            ctx.agent_ext(agent, "public_sector")["grievance"] = str(outcome["grievance"])[:200]
        served = state.setdefault("served", {})
        served[profile["id"]] = int(served.get(profile["id"], 0)) + 1

    # -- the day's record -----------------------------------------------------

    def _record(self, hook_ctx):
        ctx = hook_ctx["sim"]
        if ctx.recorder is None:
            return
        state = ctx.plugin_state(self.id)
        profiles = state.get("profiles") or {}
        served = state.get("served") or {}
        ctx.recorder.record(
            "public_sector.service",
            {
                "run": ctx.plugin_state("public_sector").get("run"),
                "day": hook_ctx.get("day"),
                "government": ctx.plugin_state("public_sector").get("government"),
                "budgets": dict(self._budgets),
                "services": [
                    {
                        "id": profile["id"],
                        "name": profile.get("name"),
                        "kind": profile.get("kind"),
                        "coverage": profile.get("coverage"),
                        "quality": profile.get("quality"),
                        "served": int(served.get(profile["id"], 0)),
                    }
                    for profile in profiles.values()
                ],
            },
        )
        state["served"] = {}


__all__ = ["CivicServicesPlugin"]
