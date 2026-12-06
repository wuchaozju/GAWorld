"""Public opinion: what the residents make of the government in office.

Two tracks, never mixed:

* **LLM** — the resident is asked what they think, given what actually
  happened to them, and answers with a sentence and a number.
* **Deterministic** — the support follows from the observable events, with
  no model at all.

**The facts decide the direction; the model explains and colours it.** The
LLM's answer is clamped to within :data:`SWING` of the deterministic
conclusion, so a model outage costs the words and nothing else, and the two
tracks stay comparable.
"""
