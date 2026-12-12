#!/usr/bin/env python3
"""Chorus Protocol benchmark: every scenario x >=5 seeds, chorus vs leader.

Writes bench/results.json (means per scenario) and prints a comparison
table. Refuses (exit 2) rather than fabricate if chorus.core is absent.
Simulation only; tick counts, no wall-clock dependence.
"""

import json
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

SEEDS = (1, 7, 42, 123, 2024)
TICKS = 600
RESULTS_PATH = os.path.join(REPO_ROOT, "bench", "results.json")

try:
    from chorus.core import SCENARIOS, run_scenario

    CORE_AVAILABLE = True
except ImportError:
    SCENARIOS = ()
    run_scenario = None
    CORE_AVAILABLE = False


def _mean(values):
    values = list(values)
    if not values:
        return None
    return round(sum(values) / len(values), 6)


def _mean_or_none(values):
    """Mean over non-None values plus the fraction that were present.

    Honest handling for sync_time / time_to_leader: a run that never
    locked contributes to the denominator of the fraction, not to a
    fabricated mean.
    """
    values = list(values)
    present = [v for v in values if v is not None]
    fraction = round(len(present) / len(values), 6) if values else 0.0
    return _mean(present), fraction


def aggregate(runs):
    """Aggregate a list of run_scenario dicts for one scenario into means."""
    chorus_sync_mean, synced_fraction = _mean_or_none(
        r["chorus"]["sync_time"] for r in runs
    )
    leader_time_mean, leader_fraction = _mean_or_none(
        r["leader"]["time_to_leader"] for r in runs
    )
    return {
        "runs": len(runs),
        "chorus": {
            "sync_time_mean": chorus_sync_mean,
            "synced_fraction": synced_fraction,
            "final_R_mean": _mean(r["chorus"]["final_R"] for r in runs),
            "quorum_fraction_mean": _mean(
                r["chorus"]["quorum_fraction"] for r in runs
            ),
            "pulses_mean": _mean(r["chorus"]["pulses"] for r in runs),
            "max_clusters_mean": _mean(r["chorus"]["max_clusters"] for r in runs),
            "split_brain_ticks_mean": _mean(
                r["chorus"]["split_brain_ticks"] for r in runs
            ),
        },
        "leader": {
            "time_to_leader_mean": leader_time_mean,
            "leader_fraction": leader_fraction,
            "quorum_fraction_mean": _mean(
                r["leader"]["quorum_fraction"] for r in runs
            ),
            "messages_mean": _mean(r["leader"]["messages"] for r in runs),
            "split_brain_ticks_mean": _mean(
                r["leader"]["split_brain_ticks"] for r in runs
            ),
            "elections_mean": _mean(r["leader"]["elections"] for r in runs),
        },
    }


def run_benchmark(seeds=SEEDS, ticks=TICKS):
    """Run all scenarios over seeds; return the results dict.

    Caller must check CORE_AVAILABLE first; this raises RuntimeError
    rather than fabricating if the core is absent.
    """
    if not CORE_AVAILABLE:
        raise RuntimeError("chorus.core is absent; refusing to fabricate results")
    scenarios = {}
    for name in SCENARIOS:
        runs = [run_scenario(name, seed=seed, ticks=ticks) for seed in seeds]
        scenarios[name] = aggregate(runs)
    return {
        "simulation": True,
        "seeds": list(seeds),
        "ticks": ticks,
        "note": (
            "Means over seeds. sync_time_mean / time_to_leader_mean average "
            "only runs that locked/elected; synced_fraction / "
            "leader_fraction give the share that did. Pulse counts vs "
            "message counts are not apples-to-apples (see SPEC.md)."
        ),
        "scenarios": scenarios,
    }


def _fmt(value, spec=".3f"):
    return "  n/a" if value is None else format(value, spec)


def print_table(results):
    print("Chorus Protocol benchmark (simulation; means over "
          f"{len(results['seeds'])} seeds, {results['ticks']} ticks)")
    print("Pulses vs messages are not apples-to-apples; see SPEC.md.\n")
    header = (
        f"{'scenario':<15} {'sync_t':>8} {'synced':>7} {'final_R':>8} "
        f"{'c_quorum':>9} {'c_split':>8} {'pulses':>9} | "
        f"{'lead_t':>8} {'l_quorum':>9} {'l_split':>8} {'msgs':>9} {'elect':>7}"
    )
    print(header)
    print("-" * len(header))
    for name, agg in results["scenarios"].items():
        c, leader = agg["chorus"], agg["leader"]
        print(
            f"{name:<15} {_fmt(c['sync_time_mean'], '.1f'):>8} "
            f"{c['synced_fraction']:>7.2f} {_fmt(c['final_R_mean']):>8} "
            f"{_fmt(c['quorum_fraction_mean']):>9} "
            f"{_fmt(c['split_brain_ticks_mean'], '.1f'):>8} "
            f"{_fmt(c['pulses_mean'], '.0f'):>9} | "
            f"{_fmt(leader['time_to_leader_mean'], '.1f'):>8} "
            f"{_fmt(leader['quorum_fraction_mean']):>9} "
            f"{_fmt(leader['split_brain_ticks_mean'], '.1f'):>8} "
            f"{_fmt(leader['messages_mean'], '.0f'):>9} "
            f"{_fmt(leader['elections_mean'], '.1f'):>7}"
        )


def main(argv=None):
    if argv:
        print("usage: benchmark.py  (no arguments)", file=sys.stderr)
        return 2
    if not CORE_AVAILABLE:
        print(
            "refusing to run benchmark: chorus.core is absent; "
            "results would be fabricated",
            file=sys.stderr,
        )
        return 2
    try:
        results = run_benchmark()
    except Exception as exc:  # failure, not usage
        print(f"benchmark failed: {exc}", file=sys.stderr)
        return 1
    with open(RESULTS_PATH, "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2)
        fh.write("\n")
    print_table(results)
    print(f"\nwrote {os.path.relpath(RESULTS_PATH, REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
