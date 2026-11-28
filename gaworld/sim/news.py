"""Reading the world's news sources and cache — the public door to ``sim._news``.

``gaworld/sim/_news.py`` is a sim private module: only ``gaworld/sim`` may
import it. Two packages outside the simulation needed the two readers at the
top of it (``gaworld/interview/local.py``, to give a resident their news
background), and importing a sim private to get them is exactly what the
architecture contract in ``tests/test_architecture.py`` forbids.

This module is the published surface: the same two functions, no new
behaviour.
"""

from __future__ import annotations

from gaworld.sim._news import load_news_cache, load_news_sources

__all__ = ["load_news_cache", "load_news_sources"]
