"""Generate a batch of residents from a described group.

The pipeline is four steps, each in its own module so a step can be tested (and
replaced) on its own:

``research``  search the open web for the group's characteristics
``distill``   two model calls turn the material into a labelled distribution
``sample``    draw residents from that distribution, deterministically
``store``     keep the distribution and its sources next to each other

:mod:`gaworld.cohort.schema` owns the shape of the distribution and the rule
that runs through all four: a number without evidence stays missing.
"""

from gaworld.cohort.sample import SampledCohort, sample_cohort
from gaworld.cohort.schema import (
    DIMENSIONS,
    FALLBACK_SHARES,
    NARRATIVE_KEYS,
    CohortProfile,
    Dimension,
    normalize_dimension,
    parse_band,
)

__all__ = [
    "DIMENSIONS",
    "FALLBACK_SHARES",
    "NARRATIVE_KEYS",
    "CohortProfile",
    "Dimension",
    "SampledCohort",
    "normalize_dimension",
    "parse_band",
    "sample_cohort",
]
