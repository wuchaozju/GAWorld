"""Alias for :mod:`gaworld.worlds.paths` — the canonical module.

This file used to own the path resolution for the dashboard. It moved to
``gaworld/worlds/paths.py`` because eleven packages outside ``gaworld/apps``
import it, and a path resolver is not an HTTP concern (see
``tests/test_architecture.py``).

The module object is replaced in ``sys.modules`` rather than re-exported member
by member: tests redirect paths by patching module-level names
(``world_paths.REPO_ROOT``, ``world_paths.effective_config``), and a copy of a
string would not carry that patch through to the functions that read it. After
the swap the two import paths are the same object, so patching either works.
"""

from __future__ import annotations

import sys

from gaworld.worlds import paths as _paths

sys.modules[__name__] = _paths
