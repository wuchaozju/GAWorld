"""PublicSectorPlugin — the government in office and what its policies do.

Active for local governance or a published national transfer standard. While on:

- ``on_simulation_start`` (priority 50, ahead of the economy's 0): snapshot
  the run's economy config as the *base*, then rewrite ``config["economy"]``
  in place from the government's policies. The economy reads its config on
  every hook, so tax, social insurance, reimbursement and the minimum wage
  follow from here on.
- ``on_day_start`` (priority 50): apply any ``schedule`` entry that is due —
  a change of government re-derives the economy from the base, never from
  the previous government's version.
- ``on_day_end`` (priority 5, before the economy's settlement at 0): pay
  unemployment benefit, pension and basic income out of the government pool
  into residents' checking accounts. Both sides are booked, so the money
  conservation audit still holds; a pool that goes negative is a deficit.
- ``on_day_end`` (priority -50, after the economy and family settle): record
  the day's fiscal row to ``public_sector.daily``.
- ``perception.compose``: each resident's first perception of a day carries
  the government brief (and what they were paid yesterday); a change of
  government is announced to everyone at their next perception.
- intervention ``public_sector.set_government(government, note)``: the
  dashboard's "switch now" — applied at the next tick through the kernel
  queue.
- intervention ``public_sector.decree(lever, value, note, broadcast)``: the
  government promulgates one policy while the city runs. The lever is set on
  the government in office and the economy is re-derived from the base with
  it, so the decree lands on the same rules a change of government would.
- intervention ``public_sector.broadcast(message, note)``: an announcement to
  every resident. Each of them reads it once, at their next perception.
- ``on_simulation_end`` (priority -100): put the base economy back, so an
  in-process caller's CONFIG is left as it was found.
"""

from __future__ import annotations

import uuid
from copy import deepcopy
from typing import Any

from gaworld.kernel import Plugin


class PublicSectorPlugin(Plugin):
    id = "public_sector"

    def setup(self, ctx):
        from gaworld.public_sector import policy

        self._policy = policy
        cfg = ctx.config.get("public_sector") or {}
        self._country = deepcopy(ctx.config.get("country") or {})
        self._standards = policy.national_minimums(self._country)
        self._enabled = policy.enabled(ctx.config)
        if not self._enabled:
            return
        self._announce = bool(cfg.get("announce", True))
        self._schedule = [e for e in cfg.get("schedule") or [] if isinstance(e, dict)]
        ctx.controller.register_intervention("public_sector.set_government", self.set_government)
        ctx.controller.register_intervention("public_sector.decree", self.decree)
        ctx.controller.register_intervention("public_sector.broadcast", self.broadcast)
        ctx.controller.register_intervention("public_sector.add_commitment", self.add_commitment)
        ctx.controller.register_intervention("public_sector.breach_commitment", self.breach_commitment)
        ctx.bus.on("on_simulation_start", self._start, priority=50)
        ctx.bus.on("on_day_start", self._day_start, priority=50)
        ctx.bus.on("on_day_end", self._pay_transfers, priority=5)
        ctx.bus.on("on_day_end", self._settle_fiscal, priority=-50)
        ctx.bus.on("on_day_end", self._record_day, priority=-49)
        ctx.bus.on("on_day_end", self._record_broadcasts, priority=-48)
        ctx.bus.on("perception.compose", self._brief, priority=5)
        ctx.bus.on("perception.compose", self._announcement, priority=4)
        # The fast-forward / long-horizon pipeline never emits
        # `perception.compose`; it collects `fast_forward.perception.sections`
        # instead. Without this, residents in a --fast-forward run never hear
        # from the government at all.
        ctx.bus.on("fast_forward.perception.sections", self._brief, priority=5)
        ctx.bus.on("fast_forward.perception.sections", self._announcement, priority=4)
        ctx.bus.on("on_simulation_end", self._restore, priority=-100)

    # -- government changes ----------------------------------------------------

    def _state(self, ctx) -> dict[str, Any]:
        return ctx.plugin_state(self.id)

    def _current_policies(self, ctx, gid, government) -> dict[str, Any]:
        """The government's policies with the decrees in force layered on top."""
        overrides = (self._state(ctx).get("overrides") or {}).get(str(gid))
        return self._policy.policies_with(government, overrides, self._standards)

    def _apply(self, ctx, government_id: str | None, *, day: Any, note: str, source: str) -> dict[str, Any]:
        state = self._state(ctx)
        gid, government = self._policy.resolve(ctx.config, government_id)
        previous = state.get("government")
        # What the outgoing government paid, so the residents can feel a cut.
        if previous and previous != gid:
            state["previous_transfers"] = dict(state.get("last_transfers") or {})
        state.update(government=gid, since_day=day, announce_seq=state.get("announce_seq", 0) + 1)
        state["government_profile"] = dict(government)
        state["government_name"] = str(government.get("name") or gid)
        state["term_days"] = int(government.get("term_days") or 365)
        government = self._honour_promises(ctx, government, gid, day)
        # A new government re-registers the beneficiaries: the roll is redrawn.
        for agent in ctx.agents or []:
            if isinstance(agent, dict):
                ctx.agent_ext(agent, self.id).pop("registered", None)
        # The announced target moves; the effective value starts climbing.
        self._sync_targets(ctx, day, reset=True)
        self._rederive(ctx)
        row = {
            "run": state["run"],
            "day": day,
            "government": gid,
            "name": government.get("name", gid),
            "previous": previous,
            "source": source,
            "note": str(note or "")[:200],
            "policies": self._current_policies(ctx, gid, government)
            if self._standards
            else self._policy.policies_of(government),
        }
        state.setdefault("history", []).append(row)
        if ctx.recorder is not None:
            ctx.recorder.record("public_sector.change", row)
        return row

    def _registered(self, ctx, agent, key) -> bool:
        """Whether this resident is on the roll for a transfer program.

        Registration is drawn once per tenure and then sticks: a resident
        who is never registered never gets the benefit, and that exclusion
        is what turns the welfare office's capacity into an inequality.
        """
        from gaworld.public_sector import offices

        state = self._state(ctx)
        ext = ctx.agent_ext(agent, self.id)
        roll = ext.setdefault("registered", {})
        if key not in roll:
            rate = offices.registration_rate(state.get("government_profile") or {})
            roll[key] = bool(ctx.rng.random() < rate)
        return bool(roll[key])

    def _honour_promises(self, ctx, government, gid, day) -> dict[str, Any]:
        """Put the promises under the new government's feet.

        A rule lever gets a floor under its value: the new government may
        not go below what was promised. A transfer is floored per resident
        at payment time instead — the promise names the people it covers,
        and the others are not its business.
        """
        from gaworld.public_sector import commitments as ps_commitments

        state = self._state(ctx)
        rows = state.get("commitments") or []
        if not rows:
            return government
        updated = dict(government)
        policies = dict(self._policy.policies_of(updated))
        for lever in self._policy.LEVERS:
            floor = ps_commitments.floors_for(rows, lever)
            if floor is None:
                continue
            current = policies.get(lever)
            below = current is None or float(current) < floor
            if below and ctx.recorder is not None:
                ctx.recorder.record(
                    "public_sector.commitment",
                    {
                        "run": state.get("run"),
                        "day": day,
                        "event": "inherited",
                        "government": gid,
                        "lever": lever,
                        "floor": floor,
                    },
                )
            if lever in self._policy.TRANSFERS:
                # A transfer is floored per resident at payment time, so the
                # new government's own number stays where it put it.
                continue
            if below:
                policies[lever] = floor
        if policies != self._policy.policies_of(updated):
            updated["policies"] = policies
        return updated

    def _government(self, ctx, gid) -> dict[str, Any]:
        """The profile of a government, read out of the config."""
        section = ctx.config.get("public_sector") or {}
        table = section.get("governments") if isinstance(section, dict) else None
        government = (table or {}).get(str(gid))
        return government if isinstance(government, dict) else {}

    def _sync_targets(self, ctx, day, *, reset: bool, immediate=None) -> dict[str, Any]:
        """Reset the execution curve wherever the announced target moved.

        Returns the effective policies — the values the residents actually
        bear, which are not the ones the government announced.

        ``reset`` is for a change of government: the new programme starts
        from whatever the economy itself says and climbs. ``immediate`` is
        for a decree: an explicit order to a ministry is obeyed at once.
        """
        from gaworld.public_sector import offices

        state = self._state(ctx)
        gid = str(state.get("government") or "")
        government = self._government(ctx, gid)
        target = self._current_policies(ctx, gid, government)
        previous = state.get("target_policies") or {}
        effective = state.setdefault("effective_policies", {})
        since = state.setdefault("policy_since", {})
        base = state.get("base_economy") or {}
        for lever in self._policy.LEVERS:
            want = target.get(lever)
            if lever in self._policy.TRANSFERS:
                # Transfers are paid in full; the welfare office's capacity
                # decides who is on the roll, not the amount.
                effective[lever] = want
                continue
            if previous.get(lever) != want:
                if want is None:
                    effective[lever] = None
                elif lever in (immediate or ()):
                    effective[lever] = want
                elif reset or effective.get(lever) is None:
                    effective[lever] = offices.base_value(lever, base)
                since[lever] = day
        state["target_policies"] = dict(target)
        return effective

    def _advance(self, ctx, day) -> None:
        """Move every rule lever one day toward its target, then re-derive."""
        from gaworld.public_sector import offices

        state = self._state(ctx)
        effective = state.get("effective_policies") or {}
        target = state.get("target_policies") or {}
        since = state.get("policy_since") or {}
        delay = offices.delay_for(ctx)
        government = self._government(ctx, str(state.get("government") or ""))
        moved = False
        for lever in self._policy.LEVERS:
            if lever in self._policy.TRANSFERS:
                continue
            want = target.get(lever)
            if want is None:
                continue
            try:
                waited = int(day) - int(since.get(lever))
            except (TypeError, ValueError):
                waited = 0
            if waited < delay:
                continue
            step = offices.step_for(ctx, government, lever)
            new = offices.advance(effective.get(lever), want, step)
            if new != effective.get(lever):
                effective[lever] = new
                moved = True
        if moved:
            self._rederive(ctx)

    def _rederive(self, ctx) -> None:
        """Write the effective policies into the live economy."""
        state = self._state(ctx)
        effective = dict(state.get("effective_policies") or {})
        for lever, spec in self._policy.LEVERS.items():
            effective.setdefault(lever, spec["neutral"])
        economy = self._policy.derive_economy(state.get("base_economy") or {}, effective)
        live = ctx.config.setdefault("economy", {})
        live.clear()
        live.update(economy)

    def set_government(
        self, ctx, government: str = "", note: str = "", source: str = "intervention"
    ) -> dict[str, Any]:
        """Put a government in office.

        ``source`` says who did it: the dashboard's switch, a scheduled
        change of office, or an election. It is on the record, so a reader
        can tell a rerun from a political change.
        """
        if not government:
            raise ValueError("set_government requires `government`")
        try:
            return self._apply(
                ctx, str(government), day=ctx.clock.day, note=note, source=str(source or "intervention")
            )
        except KeyError:
            raise ValueError(f"unknown government `{government}`") from None

    # -- decrees and announcements -------------------------------------------

    def decree(
        self,
        ctx,
        lever: str = "",
        value: Any = None,
        note: str = "",
        broadcast: bool = False,
    ) -> dict[str, Any]:
        """Promulgate one policy, and let it change the running economy now.

        The lever is set on the government in office and the economy is
        re-derived from the run's *base* with it — the same derivation a
        change of government uses, so a decree lands on the same rules a new
        government would, rather than stacking on whatever the last one left.
        """
        state = self._state(ctx)
        gid = str(state.get("government") or "")
        if not gid:
            raise ValueError("还没有政府在任")
        if str(state.get("deficit_response") or "") == "freeze":
            raise ValueError("财政冻结中，不能颁布新政策")
        section = ctx.config.get("public_sector") or {}
        table = section.get("governments") if isinstance(section, dict) else None
        government = (table or {}).get(gid)
        if not isinstance(government, dict):
            raise ValueError(f"unknown government `{gid}`")
        new_value = self._policy.normalize_lever_value(lever, value)
        overrides = state.setdefault("overrides", {}).setdefault(gid, {})
        old_value = overrides.get(str(lever), self._policy.policies_of(government).get(str(lever)))
        before = deepcopy(ctx.config.get("economy") or {})
        overrides[str(lever)] = new_value
        # A decree is an explicit order to a ministry: it is obeyed at once.
        # The rest of the programme keeps climbing toward its own target.
        self._sync_targets(ctx, ctx.clock.day, reset=False, immediate={str(lever)})
        self._rederive(ctx)
        economy = deepcopy(ctx.config.get("economy") or {})
        row = {
            "run": state.get("run"),
            "day": ctx.clock.day,
            "government": gid,
            "lever": str(lever),
            "label": self._policy.lever_label(str(lever)),
            "from": old_value,
            "to": new_value,
            "note": str(note or "")[:200],
            # What the decree moved in the economy the residents live in.
            "effect": self._policy.economy_diff(before, economy),
        }
        state.setdefault("decrees", []).append(row)
        if ctx.recorder is not None:
            ctx.recorder.record("public_sector.decree", row)
        if broadcast:
            message = f"市政府决定：{self._policy.describe_lever(str(lever), new_value)}。"
            self.broadcast(ctx, message=message, note=note)
            row["broadcast"] = True
        return row

    def add_commitment(
        self, ctx, lever: str = "", floor: float = 0.0, eligible: str = "all", note: str = ""
    ) -> dict[str, Any]:
        """Make a promise that the next government has to honour."""
        from gaworld.public_sector import commitments as ps_commitments

        if not lever:
            raise ValueError("add_commitment requires `lever`")
        row = {
            "lever": str(lever),
            "floor": float(floor or 0.0),
            "eligible": str(eligible or "all"),
            "since": ctx.clock.day,
            "note": str(note or "")[:200],
        }
        ps_commitments.validate([row])
        state = self._state(ctx)
        state.setdefault("commitments", []).append(row)
        if ctx.recorder is not None:
            ctx.recorder.record(
                "public_sector.commitment",
                {"run": state.get("run"), "day": ctx.clock.day, "event": "made", **row},
            )
        return row

    def breach_commitment(self, ctx, lever: str = "", reason: str = "") -> dict[str, Any]:
        """Break a promise on the record, so the residents can hold it against
        the government."""
        state = self._state(ctx)
        for row in state.get("commitments") or []:
            if str(row.get("lever")) != str(lever) or row.get("breached"):
                continue
            row["breached"] = True
            row["breached_on"] = ctx.clock.day
            row["breach_reason"] = str(reason or "")[:200]
            if ctx.recorder is not None:
                ctx.recorder.record(
                    "public_sector.commitment",
                    {
                        "run": state.get("run"),
                        "day": ctx.clock.day,
                        "event": "breached",
                        "lever": row.get("lever"),
                        "floor": row.get("floor"),
                        "reason": row.get("breach_reason"),
                    },
                )
            return row
        raise ValueError(f"没有可违约的承诺：{lever}")

    def broadcast(self, ctx, message: str = "", note: str = "") -> dict[str, Any]:
        """Send one announcement to every resident.

        The announcement is queued, not pushed: each resident reads it once,
        at their next perception, and the count of those who have read it is
        recorded with the announcement itself.
        """
        text = str(message or "").strip()[:400]
        if not text:
            raise ValueError("公告内容不能为空")
        state = self._state(ctx)
        seq = int(state.get("broadcast_seq") or 0) + 1
        state["broadcast_seq"] = seq
        row = {
            "run": state.get("run"),
            "seq": seq,
            "day": ctx.clock.day,
            "government": state.get("government"),
            "message": text,
            "note": str(note or "")[:200],
            "audience": len(ctx.agents or []),
            "delivered": 0,
        }
        state.setdefault("broadcasts", []).append(row)
        if ctx.recorder is not None:
            ctx.recorder.record("public_sector.broadcast", row)
        return row

    # -- hooks -----------------------------------------------------------------

    def _start(self, hook_ctx):
        ctx = hook_ctx["sim"]
        state = self._state(ctx)
        state["base_economy"] = deepcopy(ctx.config.get("economy") or {})
        # Records are appended across runs; the id lets a reader keep one run.
        state["run"] = uuid.uuid4().hex[:8]
        state["applied_schedule"] = set()
        try:
            self._apply(ctx, None, day=0, note="", source="config")
        except KeyError as exc:
            raise ValueError(f"public_sector.government `{exc.args[0]}` is not configured") from None

    def _day_start(self, hook_ctx):
        ctx = hook_ctx["sim"]
        state = self._state(ctx)
        try:
            today = int(hook_ctx.get("day") or 0)
        except (TypeError, ValueError):
            return
        # `<=` rather than `==`: a fast-forward step can start past the
        # scheduled day, and the change must still happen.
        for index, entry in enumerate(self._schedule):
            if index in state["applied_schedule"]:
                continue
            try:
                due = int(entry.get("day"))
            except (TypeError, ValueError):
                continue
            if due <= today:
                state["applied_schedule"].add(index)
                self._apply(
                    ctx, entry.get("government"), day=today, note=entry.get("note", ""), source="schedule"
                )
        # The machinery keeps turning: every rule lever moves one day closer
        # to what the government announced.
        self._advance(ctx, today)

    def _recipients(self, agent: dict[str, Any], econ: dict[str, Any]) -> set[str]:
        from gaworld.economy import finance

        status = finance.employment_status(agent)
        groups = {"everyone"}
        if status == finance.UNEMPLOYED_STATUS or econ.get("_layoff_days_remaining", 0):
            groups.add("unemployed")
        if status == "retired":
            groups.add("retired")
        return groups

    def _pay_transfers(self, hook_ctx):
        from gaworld.public_sector import commitments as ps_commitments

        ctx = hook_ctx["sim"]
        state = self._state(ctx)
        _gid, government = self._policy.resolve(ctx.config, state.get("government"))
        amounts = self._policy.transfer_amounts(self._current_policies(ctx, _gid, government))
        totals = dict.fromkeys(amounts, 0.0)
        counts = dict.fromkeys(amounts, 0)
        state["today"] = {"totals": totals, "recipients": counts}
        # What this government pays, so the next one can be compared with it.
        state["last_transfers"] = dict(amounts)
        promises = state.get("commitments") or []
        # Nothing to pay is not a reason to skip the residents: a promise may
        # still hold a floor, and a cut has to be noticed even when the new
        # government pays nothing at all.
        # The deficit brake, decided by yesterday's books.
        factor = float(state.get("austerity_factor") or 1.0)
        economy = (hook_ctx.get("extension_state") or {}).get("economy_module") or {}
        if not economy.get("enabled"):
            return
        sectors = economy.get("sectors")
        pool = round(float((sectors or {}).get("government", 0.0) or 0.0), 2)
        # The government is in the hole. It still pays — that is what
        # borrowing means — but the hole is on the record, and the deficit
        # policy decides what happens to the spending. The negative balance
        # is its liability; the money the residents hold is real, and the
        # conservation audit still balances.
        if pool < 0 and ctx.recorder is not None:
            ctx.recorder.record(
                "public_sector.deficit",
                {
                    "run": state.get("run"),
                    "day": hook_ctx.get("day"),
                    "government": state.get("government"),
                    "pool": pool,
                    "reason": "in_debt",
                },
            )
        try:
            days = max(1, int(hook_ctx.get("period_days") or 1))
        except (TypeError, ValueError):
            days = 1
        day = hook_ctx.get("day")
        for agent in hook_ctx.get("agents") or []:
            if not isinstance(agent, dict) or agent.get("family_dependant"):
                continue
            econ = agent.get("economy")
            if not isinstance(econ, dict):
                continue
            groups = self._recipients(agent, econ)
            paid: dict[str, float] = {}
            previous_transfers = state.get("previous_transfers") or {}
            cut: dict[str, float] = {}
            for key, amount in amounts.items():
                if self._policy.TRANSFERS[key][0] not in groups:
                    continue
                # A promise holds the floor for the residents it names — even
                # when the government in office pays nothing at all.
                floor = ps_commitments.floors_for(state.get("commitments") or [], key, agent)
                if floor is not None and floor > amount:
                    amount = floor
                got = 0.0
                if amount > 0 and self._registered(ctx, agent, key):
                    got = round(amount * days * factor, 2)
                    if key in self._standards:
                        got = max(got, round(self._standards[key] * days, 2))
                    paid[key] = got
                # What the outgoing government paid for this program, and what
                # this one pays: the difference is a cut, and the resident
                # feels it.
                before = float(previous_transfers.get(key, 0.0) or 0.0)
                if before and got < before - 0.01:
                    cut[key] = round(before - got, 2)
            if cut:
                ctx.agent_ext(agent, self.id).setdefault("cut", {}).update(cut)
            if not paid:
                continue
            total = round(sum(paid.values()), 2)
            accounts = econ.setdefault("accounts", {})
            accounts["checking"] = round(float(accounts.get("checking", 0) or 0) + total, 2)
            econ["daily_income"] = float(econ.get("daily_income", 0) or 0) + total
            econ["lifetime_income"] = float(econ.get("lifetime_income", 0) or 0) + total
            if isinstance(sectors, dict):
                from gaworld.economy import finance

                finance.move_government_pool(
                    economy,
                    -total,
                    "transfers",
                    day=hook_ctx.get("day"),
                    sectors=sectors,
                )
            for key, value in paid.items():
                totals[key] = round(totals[key] + value, 2)
                counts[key] += 1
            ctx.agent_ext(agent, self.id)["last_paid"] = {"day": day, "items": paid}

    def _settle_fiscal(self, hook_ctx):
        """Close the day's books: revenue, outlay, debt, and the deficit rule."""
        from gaworld.economy import finance
        from gaworld.public_sector import ledger

        ctx = hook_ctx["sim"]
        state = self._state(ctx)
        runtime = (hook_ctx.get("extension_state") or {}).get("economy_module") or {}
        flows = runtime.get("gov_flow") or {}
        flow = flows.get(str(hook_ctx.get("day"))) or {}
        sectors = runtime.get("sectors") if isinstance(runtime.get("sectors"), dict) else {}
        day = hook_ctx.get("day")
        revenue = round(float(flow.get("in") or 0.0), 2)
        program_out = round(float(flow.get("out") or 0.0), 2)
        options = (ctx.config.get("public_sector") or {}).get("options") or {}
        try:
            admin_rate = float(options.get("admin_cost_rate", 0.02))
        except (TypeError, ValueError):
            admin_rate = 0.02
        # Running the programs costs what running them costs. The money goes
        # to the firms pool — the government buys services from the city —
        # so the system's total is unchanged.
        admin_cost = round(program_out * admin_rate, 2)
        if admin_cost:
            finance.move_government_pool(runtime, -admin_cost, "admin", day=day, sectors=sectors)
            finance.move_sector_pool(runtime, "firms", admin_cost, sectors=sectors)
            program_out = round(program_out + admin_cost, 2)
        pool = round(float(sectors.get("government", 0.0) or 0.0), 2)
        debt = max(0.0, -pool)
        interest = round(debt * ledger.DAILY_INTEREST, 2)
        if interest:
            # The interest is paid to the bank the government borrows from.
            finance.move_government_pool(runtime, -interest, "interest", day=day, sectors=sectors)
            finance.move_sector_pool(runtime, "bank", interest, sectors=sectors)
            program_out = round(program_out + interest, 2)
            pool = round(float(sectors.get("government", 0.0) or 0.0), 2)
        rows = state.setdefault("ledger_rows", [])
        rows.append(
            {
                "day": day,
                "revenue": revenue,
                "outlay": program_out,
                "net": round(revenue - program_out, 2),
                "pool": pool,
                "debt": round(debt, 2),
                "interest": interest,
                "admin_cost": admin_cost,
                "by_reason": flow.get("by_reason") or {},
            }
        )
        annualized = ledger.annualized_revenue(rows)
        try:
            limit = float(options.get("deficit_limit", 0.30))
        except (TypeError, ValueError):
            limit = 0.30
        response = ledger.policy_response(
            str(options.get("deficit_policy") or "debt"),
            debt=debt,
            annualized=annualized,
            limit=limit,
        )
        transfers = state.get("today", {}).get("totals", {}) or {}
        adjustable = sum(float(value or 0.0) for value in transfers.values())
        state["deficit_response"] = response
        state["austerity_factor"] = (
            ledger.austerity_factor(debt, annualized, limit, adjustable) if response == "austerity" else 1.0
        )
        if ctx.recorder is not None:
            ctx.recorder.record(
                "public_sector.fiscal",
                {
                    "run": state.get("run"),
                    "day": day,
                    "government": state.get("government"),
                    "revenue": revenue,
                    "outlay": program_out,
                    "net": round(revenue - program_out, 2),
                    "pool": pool,
                    "debt": round(debt, 2),
                    "interest": interest,
                    "admin_cost": admin_cost,
                    "deficit_ratio": ledger.deficit_ratio(debt, annualized),
                    "annualized_revenue": annualized,
                    "response": response,
                    "by_reason": flow.get("by_reason") or {},
                },
            )
            ctx.recorder.record(
                "public_sector.metrics",
                dict(
                    {
                        "run": state.get("run"),
                        "day": day,
                        "government": state.get("government"),
                    },
                    **ledger.metrics(hook_ctx.get("agents") or []),
                ),
            )

    def _record_day(self, hook_ctx):
        ctx = hook_ctx["sim"]
        if ctx.recorder is None:
            return
        state = self._state(ctx)
        economy = (hook_ctx.get("extension_state") or {}).get("economy_module") or {}
        sectors = economy.get("sectors") if isinstance(economy.get("sectors"), dict) else {}
        today = state.get("today") or {}
        coverage = {}
        if self._standards:
            distributed = ctx.config.get("distributed") or {}
            coverage = {
                "country": self._country,
                "period_days": hook_ctx.get("period_days") or 1,
                "economy_enabled": bool(economy.get("enabled")),
                "node": distributed.get("node_id") if distributed.get("enabled") else None,
            }
        ctx.recorder.record(
            "public_sector.daily",
            {
                "run": state.get("run"),
                "day": hook_ctx.get("day"),
                "government": state.get("government"),
                **coverage,
                "transfers": today.get("totals", {}),
                "recipients": today.get("recipients", {}),
                "transfers_total": round(sum((today.get("totals") or {}).values()), 2),
                "government_balance": sectors.get("government"),
                # What the government announced, and what the residents bear.
                "target_policies": dict(state.get("target_policies") or {}),
                "effective_policies": dict(state.get("effective_policies") or {}),
            },
        )

    def _brief(self, hook_ctx):
        if not self._announce:
            return None
        ctx = hook_ctx["sim"]
        agent = hook_ctx["agent"]
        state = self._state(ctx)
        ext = ctx.agent_ext(agent, self.id)
        day = hook_ctx.get("day")
        seq = state.get("announce_seq", 0)
        lines = []
        if ext.get("seen_seq") != seq and len(state.get("history", [])) > 1:
            last = state["history"][-1]
            lines.append(
                f"本市政府更迭：{last['name']}上任" + (f"（{last['note']}）" if last.get("note") else "")
            )
        elif ext.get("brief_day") == day:
            return None
        ext["seen_seq"] = seq
        ext["brief_day"] = day
        _gid, government = self._policy.resolve(ctx.config, state.get("government"))
        lines.append(
            self._policy.brief({**government, "policies": self._current_policies(ctx, _gid, government)})
        )
        if self._standards:
            standards = "、".join(self._policy.describe_lever(k, v) for k, v in self._standards.items())
            lines.append(f"{self._country['name']}的国家最低标准为{standards}。")
        # The payment record is *read*, not consumed: the opinion module
        # reads the same record to work out whether the government came
        # through for this resident. The resident is told once per payment
        # day, which is what the brief's own guard already does.
        last_paid = ext.get("last_paid") or None
        if last_paid and int(last_paid.get("day", -1)) != int(ext.get("brief_paid_day", -1)):
            items = "、".join(
                f"{self._policy.TRANSFERS[key][1]} {value:g} 元" for key, value in last_paid["items"].items()
            )
            lines.append(f"你上次结算领到：{items}")
            ext["brief_paid_day"] = last_paid.get("day")
        return ["公共部门：" + " ".join(lines)]

    def _announcement(self, hook_ctx):
        """A government announcement reaches every resident, once.

        Deliberately independent of the daily brief: the brief follows the
        ``announce`` setting, but an announcement is an explicit act and is
        always read.
        """
        ctx = hook_ctx["sim"]
        state = self._state(ctx)
        broadcasts = state.get("broadcasts") or []
        if not broadcasts:
            return None
        agent = hook_ctx["agent"]
        ext = ctx.agent_ext(agent, self.id)
        seen = int(ext.get("seen_broadcast") or 0)
        lines: list[str] = []
        for row in broadcasts:
            seq = int(row.get("seq") or 0)
            if seq <= seen:
                continue
            lines.append("市政府公告：" + str(row.get("message") or ""))
            seen = seq
            row["delivered"] = int(row.get("delivered") or 0) + 1
        if not lines:
            return None
        ext["seen_broadcast"] = seen
        return lines

    def _record_broadcasts(self, hook_ctx):
        """Record how many residents have read each announcement so far."""
        ctx = hook_ctx["sim"]
        if ctx.recorder is None:
            return
        state = self._state(ctx)
        for row in state.get("broadcasts") or []:
            delivered = int(row.get("delivered") or 0)
            if delivered == int(row.get("recorded_delivered") or 0):
                continue
            row["recorded_delivered"] = delivered
            ctx.recorder.record("public_sector.broadcast", dict(row))

    def _restore(self, hook_ctx):
        ctx = hook_ctx["sim"]
        state = self._state(ctx)
        state.pop("overrides", None)
        base = state.get("base_economy")
        if base is None:
            return
        live = ctx.config.setdefault("economy", {})
        live.clear()
        live.update(deepcopy(base))
