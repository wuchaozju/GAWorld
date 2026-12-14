"""Built-in plugin assembly.

This is the domain-side aggregation point the design doc calls
``gaworld.plugins.builtin`` — the ONE place that may import built-in plugin
classes. The kernel never imports domain logic; the simulator registers
these instances before ``registry.setup_all``.

Third-party plugins do not belong here: declare them in ``CONFIG["plugins"]``
or via the ``gaworld.plugins`` entry-point group instead.
"""

from __future__ import annotations


def validate_runtime_config(config):
    """Run built-in preflight checks outside warning-only plugin setup."""
    if (config.get("background_population") or {}).get("enabled"):
        from gaworld.background.plugin import configured

        configured(config)
    if (config.get("resident_feed") or {}).get("enabled"):
        # Each distributed node has its own copy of the run's memory directory.
        distributed = config.get("distributed") or {}
        if (config.get("cluster") or {}).get("enabled") or (
            distributed.get("enabled") and distributed.get("local_agent_ids")
        ):
            raise ValueError("线上社区需要同一世界的居民共享存储，目前支持单机仿真。")
    if config.get("real_routes"):
        from gaworld.world.street_routes import validate as validate_streets

        validate_streets(config)
    if config.get("human_behavior", {}).get("enabled", False):
        raise ValueError(
            "UNSUPPORTED_FEATURE: HBE legacy/server launch is not adapted; use the offline HBE CLI"
        )
    from gaworld.group.plugin import validate_config as validate_group_config
    from gaworld.holiday import validate_config as validate_holiday_config
    from gaworld.organizations.validation import validate_config
    from gaworld.public_sector.policy import validate_config as validate_public_sector_config

    if (config.get("education") or {}).get("enabled"):
        from gaworld.education.catalog import validate

        validate(config["education"])
    if (config.get("implicit_learning") or {}).get("enabled"):
        from gaworld.cognition.implicit_learning import learning_config

        learning_config(config["implicit_learning"])
    from gaworld.population.lifecycle import validate as validate_lifecycle

    validate_lifecycle(config)
    validate_config(config)
    validate_group_config(config)
    validate_holiday_config(config)
    validate_public_sector_config(config)


def builtin_plugins(*, engine_mode="legacy"):
    """Instantiate the built-in plugins (K3 migration adds one per stage)."""
    if engine_mode == "hbe":
        from gaworld.human_behavior.plugin import HumanBehaviorPlugin

        return [HumanBehaviorPlugin()]
    if engine_mode != "legacy":
        raise ValueError(f"Unknown engine mode: {engine_mode}")
    from gaworld.background.plugin import BackgroundPopulationPlugin
    from gaworld.behavior.plugin import DynamicBehaviorPlugin
    from gaworld.city.indicators_plugin import CityIndicatorsPlugin
    from gaworld.cluster.plugin import ClusterSyncPlugin
    from gaworld.cognition.implicit_learning import ImplicitLearningPlugin
    from gaworld.collaboration.plugin import CollaborationPlugin
    from gaworld.creativity.plugin import CabinetCreativityPlugin
    from gaworld.crowdsourcing.plugin import CrowdsourcingPlugin
    from gaworld.economy.plugin import EconomyPlugin
    from gaworld.education.plugin import EducationPlugin
    from gaworld.elections.plugin import ElectionsPlugin
    from gaworld.events.impact_plugin import EventImpactPlugin
    from gaworld.events.plugin import LifeEventsPlugin
    from gaworld.family.plugin import FamilyPlugin
    from gaworld.goals_plugin import GoalsPlugin
    from gaworld.group.plugin import GroupPlugin
    from gaworld.health.plugin import HealthPlugin
    from gaworld.holiday.plugin import HolidayPlugin
    from gaworld.infosources.plugin import InfoSourcesPlugin
    from gaworld.interests_plugin import InterestsPlugin
    from gaworld.knowledge.plugin import KnowledgeChannelPlugin
    from gaworld.media.plugin import MediaPlugin
    from gaworld.moltbook.plugin import MoltbookPlugin
    from gaworld.moral.plugin import MoralPlugin
    from gaworld.multiplayer.plugin import MultiplayerPlugin
    from gaworld.organizations.plugin import OrganizationsPlugin
    from gaworld.personality.plugin import BigFivePlugin
    from gaworld.plugins.performance import PerformancePlugin
    from gaworld.plugins.run_recap import RunRecapPlugin
    from gaworld.policy.plugin import InterventionPlugin
    from gaworld.population.lifecycle import ResidentLifecyclePlugin
    from gaworld.public_opinion.plugin import PublicOpinionPlugin
    from gaworld.public_sector.civic_window import CivicWindowPlugin
    from gaworld.public_sector.plugin import PublicSectorPlugin
    from gaworld.sim.event_effect import CognitionCachePlugin
    from gaworld.skills.plugin import SkillsPlugin
    from gaworld.social.feed_plugin import ResidentFeedPlugin
    from gaworld.social.plugin import DynamicFriendshipsPlugin
    from gaworld.travel.plugin import TravelPlugin
    from gaworld.work.plugin import RealWorkPlugin
    from gaworld.work.technology import WorkTechnologyPlugin
    from gaworld.world.home_plugin import HomeEnvironmentPlugin
    from gaworld.world.plugin import (
        LocalPhysicalPlugin,
        RoomsPlugin,
        SpatialPreferencesPlugin,
        TrafficPlugin,
        TransportHabitPlugin,
        VehicleOwnershipPlugin,
        VenueCapacityPlugin,
    )

    return [
        # First: personality is a read-only prerequisite layer. Seeding it
        # before any other `agents.built` handler means a subsystem that later
        # wants to consult traits at build time can, without a reordering.
        BigFivePlugin(),
        # Health reads Big Five (neuroticism shifts the mental baseline), so it
        # is seeded right after the traits and before the events that move it.
        HealthPlugin(),
        # Timing observes work without changing resident decisions.
        PerformancePlugin(),
        CognitionCachePlugin(),
        RunRecapPlugin(),
        CityIndicatorsPlugin(),
        # Media diets read Big Five openness, so they are built after traits
        # are seeded and before the simulator's own news bootstrap runs.
        InfoSourcesPlugin(),
        KnowledgeChannelPlugin(),
        # The city's own press: the daily broadcast, and what it does to the
        # residents it reaches. Sits next to the media diets because both
        # answer the same question — what does this person read.
        MediaPlugin(),
        InterventionPlugin(),
        SkillsPlugin(),
        InterestsPlugin(),
        GoalsPlugin(),
        LifeEventsPlugin(),
        # Assesses events and lands their impacts on economy / family /
        # schedule / environment. Registered after LifeEvents because it
        # reads the events that plugin drained; the impacts it emits are
        # applied by whichever plugin owns that domain, whenever it runs.
        EventImpactPlugin(),
        EconomyPlugin(),
        # Rewrites the economy's config from the government in office and pays
        # its transfers; its hooks carry explicit priorities around Economy's.
        PublicSectorPlugin(),
        CivicWindowPlugin(),
        # Reads what the government did for each resident, so it comes after
        # the public sector and before anything that might ask how the city
        # feels about its government.
        PublicOpinionPlugin(),
        # Reads the residents' support for the government in office, so it
        # comes after the public opinion module.
        ElectionsPlugin(),
        # Family sits after Economy so its day-end billing (priority -10)
        # lands on top of an already-settled day.
        FamilyPlugin(),
        ResidentLifecyclePlugin(),
        EducationPlugin(),
        # Travel reads the relationship obligation the social layer maintains
        # and bills fares through Economy, so it comes after both.
        TravelPlugin(),
        LocalPhysicalPlugin(),
        # Ownership is a precondition of mode choice, so it is assigned
        # whether or not the congestion layer is switched on.
        VehicleOwnershipPlugin(),
        # Habits are decided from ownership, so they come right after it.
        TransportHabitPlugin(),
        # Traffic rides the same tick refresh as LocalPhysical and must commit
        # the previous tick's flows before any agent plans a trip this tick.
        TrafficPlugin(),
        # After LocalPhysical (same tick refresh); its move validator registers
        # at priority -10 so it runs after location_exists / venue_open.
        VenueCapacityPlugin(),
        # Inert unless `local_physical.rooms.enabled`: seats each resident in a
        # room after the move stage (the venue-capacity validator above may
        # already have picked the room for a trip).
        RoomsPlugin(),
        RealWorkPlugin(),
        WorkTechnologyPlugin(),
        DynamicBehaviorPlugin(),
        DynamicFriendshipsPlugin(),
        ResidentFeedPlugin(),
        SpatialPreferencesPlugin(),
        ImplicitLearningPlugin(),
        CabinetCreativityPlugin(),
        # P5: per-agent home design + at-home perception. Comes after local-
        # physical so the at-home snippet layers on top of the crowd / open
        # snapshot when both fire.
        HomeEnvironmentPlugin(),
        CollaborationPlugin(),
        CrowdsourcingPlugin(),
        # After every other filter of `action.selected`, so a person playing a
        # resident has the last word on what that resident does.
        MultiplayerPlugin(),
        # Moral accounting rides the same filter, and sits *after* the
        # multiplayer one on purpose: the credit has to be attached to the
        # action the resident actually ended up doing, and a player's
        # override is part of that. It contributes its own candidates
        # through `action.candidates`, which is order-independent.
        MoralPlugin(),
        # A distributed world's tick sync: after the wait for players, so a
        # tick first waits for the people, then for the other machines.
        ClusterSyncPlugin(),
        # Last: it only observes (post_step buffer, day-end post) and must see
        # the step after every filter above has had its say.
        MoltbookPlugin(),
        BackgroundPopulationPlugin(),
        # Inert unless `simulation_mode: "group"` (or `group.enabled` telemetry).
        # Its day-end handler carries its own priority, so position here only
        # orders its day-start cohort shift after the others' day start.
        GroupPlugin(),
        # Holiday mode sits between Group and Organizations: both final-round
        # plugins have no `requires`, so a single obs+audit pair keeps the
        # topo order matching the registration list — the
        # ``test_extension_hooks_resolve`` exact-equality check demands.
        HolidayPlugin(),
        OrganizationsPlugin(),
    ]
