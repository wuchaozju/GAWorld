"""Alias for :mod:`gaworld.sim.longrun` — the canonical module.

The long-horizon planning primitives (``plan_horizon``, ``span_days``,
``LONG_RUN_STATE_KEYS``, ``simulate_agent_day``, …) were never private: the
dashboard, ``research``, ``forecast``, ``group`` and ``travel`` all call them,
which is why the module kept leaking out of ``gaworld/sim``. It is now
``gaworld/sim/longrun.py`` and this name remains for existing callers.

The module object is swapped in ``sys.modules`` rather than re-exported member
by member so ``import gaworld.sim._fastforward as ff`` and ``ff.<anything>``
keep resolving to one object — the tests import it that way.
"""

from __future__ import annotations

import sys

from gaworld.sim import longrun as _longrun

sys.modules[__name__] = _longrun
