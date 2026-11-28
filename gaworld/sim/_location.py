"""Re-export shim — the code moved to :mod:`gaworld.world.location`.

Kept so ``from gaworld.sim._location import move_agent`` (the sim stages and
four tests) and ``gaworld.sim._utils``-style imports keep resolving. The module
object *is* the real one, so patching an attribute here patches it there too.
New code should import from ``gaworld.world.location``.
"""

from __future__ import annotations

import sys

from gaworld.world import location as _real

sys.modules[__name__] = _real
