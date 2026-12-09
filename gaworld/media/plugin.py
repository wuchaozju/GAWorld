"""MediaPlugin — the city's press, and what it does to the people it reaches.

A city has media. This plugin is that layer:

- ``on_day_start`` — each outlet with ``auto_digest`` publishes a digest of
  the day's city events (weather, the economy, politics, technology) and of
  whatever the government announced. Deterministic, no model call: the digest
  is a function of the day's events, so a run stays reproducible and free.
- intervention ``media.publish(outlet, title, body, topic, tone, importance,
  broadcast)`` — publish one message now, through the kernel queue, so a
  researcher can put a message in front of the city while it runs.
- ``perception.compose`` (and the fast-forward twin) — every resident meets
  the messages published since they last looked, each one filtered by
  :mod:`gaworld.media.reach`: does this person use this medium, and would
  they notice this headline. A resident who reads it gets a line in their
  perception, a row in their memory, and a small, capped change in the state
  variables the decision loop already reads.
- ``on_day_end`` — the day's reach: how many residents each message reached,
  per outlet.

Everything the layer produces is inspectable: ``output/media/messages.jsonl``
holds what was published, ``output/media/stats.json`` the daily reach, and
the shared record stream carries ``media.publish`` / ``media.read`` rows.

Deliberately *not* here: the outside world's feeds. Those belong to
:mod:`gaworld.infosources` — what a resident reads from beyond the city.
This layer is the city talking to itself.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from gaworld.kernel import Plugin
from gaworld.logging_setup import get_logger

_LOG = get_logger("gaworld.media.plugin")

#: Below this many characters a digest is not worth publishing.
MIN_BODY_CHARS = 4


class MediaPlugin(Plugin):
    id = "media"

    def setup(self, ctx):
        from gaworld.media import digest as digest_impl
        from gaworld.media import outlets as outlets_impl
        from gaworld.media import reach as reach_impl

        self._digest = digest_impl
        self._outlets_impl = outlets_impl
        self._reach = reach_impl
        cfg = ctx.config.get("media") or {}
        self._cfg = cfg if isinstance(cfg, dict) else {}
        self._enabled = bool(self._cfg.get("enabled", True))
        self._outlets = outlets_impl.load_outlets(self._cfg.get("outlets"))
        self._outlets_by_id = outlets_impl.by_id(self._outlets)
        self._seed = ctx.config.get("random_seed", 42)
        if not self._enabled:
            _LOG.info("media plugin disabled by config")
            return
        ctx.controller.register_intervention("media.publish", self.publish)
        # The digest is built from the day's city events, which the day-start
        # hook carries. Priority 45 puts it after the public sector's own
        # day-start work (50), so a policy that lands today can be reported.
        ctx.bus.on("on_day_start", self._day_start, priority=45)
        ctx.bus.on("perception.compose", self._perception, priority=18)
        # Fast-forward runs no ticks, so `perception.compose` never fires
        # there; the coarse pipeline collects these sections instead.
        ctx.bus.on("fast_forward.perception.sections", self._perception, priority=18)
        ctx.bus.on("on_day_end", self._day_end, priority=-60)

    # -- publishing ----------------------------------------------------------

    def publish(
        self,
        ctx,
        outlet: str = "",
        title: str = "",
        body: str = "",
        topic: str = "",
        tone: float = 0.0,
        importance: float = 0.5,
        broadcast: bool = False,
    ) -> dict[str, Any]:
        """Publish one message now.

        ``outlet`` names a registered outlet (empty = the first enabled one).
        ``broadcast`` marks it as a city-wide notice: everybody sees it, and
        what differs between readers is only how hard it lands.
        """
        from gaworld.media.schema import Message

        headline = str(title or "").strip()
        if not headline:
            raise ValueError("publish requires a `title`")
        outlet_id = str(outlet or "").strip()
        if not outlet_id:
            enabled = [o for o in self._outlets if o.enabled]
            if not enabled:
                raise ValueError("no media outlet is enabled")
            outlet_id = enabled[0].id
        target = self._outlets_by_id.get(outlet_id)
        if target is None:
            raise ValueError(f"unknown outlet {outlet_id!r}; known: {sorted(self._outlets_by_id)}")

        state = ctx.plugin_state(self.id)
        seq = int(state.get("seq") or 0) + 1
        state["seq"] = seq
        day = state.get("day")
        try:
            day = int(day)
        except (TypeError, ValueError):
            day = int(ctx.clock.day)
        message = Message(
            id=f"m{seq:05d}",
            outlet_id=target.id,
            title=headline,
            body=str(body or "").strip(),
            topic=str(topic or "社会"),
            tone=_num(tone, 0.0),
            importance=_num(importance, 0.5),
            day=day,
            time_str=str(ctx.clock.time_str),
            source="manual",
            broadcast=bool(broadcast),
        )
        self._record_message(ctx, message)
        return message.to_dict()

    def _record_message(self, ctx, message) -> None:
        """Put a message on the wire: state, file, record stream."""
        state = ctx.plugin_state(self.id)
        messages = state.setdefault("messages", [])
        if any(existing.id == message.id for existing in messages):
            return  # already published (a re-fired day start must not double-post)
        messages.append(message)
        # Reported at the next day end, whatever pipeline produced it: the
        # tick path and the coarse path close their days differently.
        unreported = state.setdefault("unreported", [])
        unreported.append(message.id)
        state.setdefault("published_count", int(state.get("published_count") or 0) + 1)
        row = message.to_dict()
        self._append_jsonl(self._messages_path(ctx), row)
        if ctx.recorder is not None:
            ctx.recorder.record("media.publish", row)

    # -- the daily broadcast --------------------------------------------------

    def _day_start(self, hook_ctx):
        ctx = hook_ctx["sim"]
        day = hook_ctx.get("day")
        try:
            day = int(day)
        except (TypeError, ValueError):
            day = int(ctx.clock.day)
        auto_cfg = self._cfg.get("auto_digest") or {}
        state = ctx.plugin_state(self.id)
        # The plugin's own idea of "today": a message published during this
        # day carries this stamp, whichever pipeline we are in.
        state["day"] = day
        if not bool(auto_cfg.get("enabled", True)):
            return
        items = self._digest.items_from_env(hook_ctx.get("env_events"))
        items.extend(self._policy_items(ctx))
        if not items:
            return
        for outlet in self._outlets:
            if not outlet.enabled or not outlet.auto_digest:
                continue
            message = self._digest.build_digest(outlet, items, day=day)
            if message is None:
                continue
            self._record_message(ctx, message)
            state.setdefault("digest_day", day)

    def _policy_items(self, ctx) -> list[dict[str, Any]]:
        """Government announcements the media reports on.

        Read through the plugin-state contract rather than by importing the
        public-sector package: a plugin may read another plugin's state, but
        not its internals.
        """
        state = ctx.plugin_state(self.id)
        seen = set(state.get("policy_seen") or [])
        public = ctx.plugin_state("public_sector")
        rows = []
        for row in public.get("broadcasts") or []:
            if not isinstance(row, dict):
                continue
            seq = int(row.get("seq") or 0)
            if seq in seen:
                continue
            seen.add(seq)
            rows.append(row)
        if rows:
            state["policy_seen"] = sorted(seen)
        return self._digest.items_from_policy(rows)

    # -- delivery -------------------------------------------------------------

    def _perception(self, hook_ctx):
        """What this resident sees of the media today.

        One message is delivered at most once per resident: the exposure draw
        is seeded by (run, outlet, message, resident), so it does not change
        with the order residents are processed in, and a resident who was not
        exposed never sees it later either.
        """
        ctx = hook_ctx["sim"]
        agent = hook_ctx.get("agent")
        if not isinstance(agent, dict):
            return None
        messages = ctx.plugin_state(self.id).get("messages") or []
        if not messages:
            return None
        ext = ctx.agent_ext(agent, self.id)
        read = set(ext.get("read") or [])
        # A message this resident was not exposed to is settled too: the draw
        # is seeded, so asking again every tick would answer the same way.
        settled = read | set(ext.get("settled") or [])
        pending = [m for m in messages if m.id not in settled]
        if not pending:
            return None

        interests = self._interests(agent, hook_ctx.get("day"))
        reach_cfg = self._cfg.get("reach") or {}
        effect_cfg = self._cfg.get("effects") or {}
        lines: list[str] = []
        for message in pending:
            outlet = self._outlets_by_id.get(message.outlet_id)
            if outlet is None:
                continue
            if not self._reach.is_exposed(
                agent,
                outlet,
                message,
                config=reach_cfg,
                seed=self._seed,
                interests=interests,
            ):
                settled.add(message.id)
                continue
            settled.add(message.id)
            read.add(message.id)
            lines.append(self._deliver(ctx, agent, outlet, message, effect_cfg, hook_ctx))
        ext["settled"] = sorted(settled)
        if not lines:
            return None
        ext["read"] = sorted(read)
        return [line for line in lines if line]

    def _deliver(self, ctx, agent, outlet, message, effect_cfg, hook_ctx) -> str:
        """Land one message in a resident's perception, memory and state."""
        from gaworld.media.schema import KIND_LABELS_ZH

        deltas = self._reach.state_deltas(agent, message, outlet, config=effect_cfg)
        applied = self._apply_deltas(ctx, agent, deltas, day=hook_ctx.get("day", message.day))
        ext = ctx.agent_ext(agent, self.id)
        ext.setdefault("read_count", 0)
        ext["read_count"] = int(ext["read_count"]) + 1
        state = ctx.plugin_state(self.id)
        delivered = state.setdefault("delivered", {})
        delivered[message.id] = int(delivered.get(message.id) or 0) + 1

        label = KIND_LABELS_ZH.get(outlet.kind, outlet.kind)
        head = "全市广播" if message.broadcast else label
        line = f"{head}（{outlet.name}）：{message.title}"
        if message.body:
            line += f"。{message.body}"

        day = hook_ctx.get("day", message.day)
        try:
            from gaworld.memory.store import append_memory_record

            append_memory_record(
                agent,
                f"【{outlet.name}】{message.title}" + (f"：{message.body}" if message.body else ""),
                entry_type="media_read",
                day=int(day) if str(day).lstrip("-").isdigit() else None,
                time_str=str(hook_ctx.get("time_str") or message.time_str or ""),
            )
        except Exception as exc:  # a memory write must not break the tick
            _LOG.warning("media memory write failed: %s", exc)

        if ctx.recorder is not None:
            ctx.recorder.record(
                "media.read",
                {
                    "message_id": message.id,
                    "outlet_id": outlet.id,
                    "outlet_kind": outlet.kind,
                    "agent_id": agent.get("id"),
                    "agent_name": agent.get("name", ""),
                    "day": day,
                    "time_str": hook_ctx.get("time_str", ""),
                    "topic": message.topic,
                    "tone": message.tone,
                    "importance": message.importance,
                    "broadcast": message.broadcast,
                    "source": message.source,
                    "deltas": applied,
                },
            )
        return line

    def _apply_deltas(self, ctx, agent, deltas: dict[str, float], *, day: Any = None) -> dict[str, float]:
        """Apply the state change, under the per-day ceiling."""
        if not deltas:
            return {}
        effect_cfg = self._cfg.get("effects") or {}
        ext = ctx.agent_ext(agent, self.id)
        try:
            day_key = int(day)
        except (TypeError, ValueError):
            day_key = int(ctx.clock.day)
        totals = ext.get("day_effects")
        if not isinstance(totals, dict) or totals.get("day") != day_key:
            totals = {"day": day_key}
            ext["day_effects"] = totals
        state = agent.get("state")
        if not isinstance(state, dict):
            return {}
        applied: dict[str, float] = {}
        for key, delta in deltas.items():
            cap = effect_cfg.get(f"daily_{key}_cap")
            if cap is None:
                cap = 0.08
            used = float(totals.get(key) or 0.0)
            room = float(cap) - used
            if room <= 0:
                continue
            step = max(-room, min(room, float(delta)))
            if abs(step) < 1e-9:
                continue
            current = float(state.get(key, 0.5))
            state[key] = max(0.0, min(1.0, current + step))
            totals[key] = used + step
            applied[key] = round(step, 6)
        return applied

    # -- the day's reach ------------------------------------------------------

    def _day_end(self, hook_ctx):
        ctx = hook_ctx["sim"]
        state = ctx.plugin_state(self.id)
        day = hook_ctx.get("day")
        messages = state.get("messages") or []
        delivered = state.get("delivered") or {}
        population = len(hook_ctx.get("agents") or ctx.agents or [])
        pending = set(state.get("unreported") or [])
        rows = []
        for message in messages:
            if pending and message.id not in pending:
                continue
            reached = int(delivered.get(message.id) or 0)
            rows.append(
                {
                    "message_id": message.id,
                    "outlet_id": message.outlet_id,
                    "title": message.title,
                    "topic": message.topic,
                    "source": message.source,
                    "broadcast": message.broadcast,
                    "reached": reached,
                    "population": population,
                    "reach_rate": round(reached / population, 4) if population else 0.0,
                }
            )
        if pending:
            state["unreported"] = []
        if not rows:
            return
        summary = {
            "day": day,
            "population": population,
            "published": len(rows),
            "reads": sum(row["reached"] for row in rows),
            "messages": rows,
        }
        stats = self._load_stats(ctx)
        stats[str(day)] = summary
        self._write_json(self._stats_path(ctx), stats)
        if ctx.recorder is not None:
            ctx.recorder.record("media.daily", summary)

    # -- helpers --------------------------------------------------------------

    def _interests(self, agent: dict[str, Any], day: Any = None) -> list[str]:
        """The resident's interest words — the same ones the media diet uses.

        Cached per day: the words come from the profile text, and the
        perception hook fires on every tick, so re-deriving them each tick
        would be a needless cost.
        """
        ext = agent.get("ext")
        ext = ext if isinstance(ext, dict) else {}
        own = ext.setdefault(self.id, {})
        try:
            day_key = int(day)
        except (TypeError, ValueError):
            day_key = None
        cached = own.get("interests")
        if isinstance(cached, dict) and (day_key is None or cached.get("day") == day_key):
            return list(cached.get("words") or [])
        try:
            from gaworld.infosources.diet import extract_interest_keywords

            words = extract_interest_keywords(agent)
        except Exception as exc:
            _LOG.debug("media: interest keywords unavailable (%s)", exc)
            words = []
        own["interests"] = {"day": day_key, "words": list(words)}
        return list(words)

    def _messages_path(self, ctx) -> Path:
        return Path(self.output_dir(ctx)) / "messages.jsonl"

    def _stats_path(self, ctx) -> Path:
        return Path(self.output_dir(ctx)) / "stats.json"

    def _append_jsonl(self, path: Path, row: dict[str, Any]) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        except OSError as exc:
            _LOG.warning("media: append to %s failed: %s", path, exc)

    def _load_stats(self, ctx) -> dict[str, Any]:
        path = self._stats_path(ctx)
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _write_json(self, path: Path, data: dict[str, Any]) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError as exc:
            _LOG.warning("media: write %s failed: %s", path, exc)


def _num(value: Any, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return float(default)
    if num != num:
        return float(default)
    return num


__all__ = ["MediaPlugin"]
