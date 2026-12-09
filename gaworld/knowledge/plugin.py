"""Make delivered knowledge available to normal and coarse simulation prompts."""

from gaworld.kernel import Plugin
from gaworld.knowledge.store import database, recall


class KnowledgeChannelPlugin(Plugin):
    id = "knowledge_channel"

    def setup(self, ctx):
        self.path = database(ctx.config)
        ctx.bus.on("perception.sections", self.section)
        ctx.bus.on("fast_forward.perception.sections", self.section)

    def section(self, hook):
        agent = hook["agent"]
        query = " ".join(
            str(v or "")
            for v in (
                hook.get("scheduled_activity"),
                hook.get("social_context"),
                agent.get("job"),
                agent.get("goals"),
            )
        )
        return recall(self.path, int(agent["id"]), query) or None
