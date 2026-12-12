"""Chorus Protocol: consensus-by-synchronisation simulation.

See ``chorus.core`` for the model, its limits, and the scenario definitions.
"""

from chorus.core import ChorusNetwork, LeaderBaseline, SCENARIOS, run_scenario

__all__ = ["ChorusNetwork", "LeaderBaseline", "run_scenario", "SCENARIOS"]
